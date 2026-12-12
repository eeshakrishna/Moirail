"""
Background jobs: chapter indexing and contradiction scans, with real stages.

An upload stores the chapter text and returns at once with a job. The job
then runs in the background and records each stage as it actually starts,
with counts (entities found, facts stored, pairs checked, pairs left), so a
client can poll GET /jobs/{id} and show true progress.

Jobs of one story run one at a time (a per-story lock): two scans of the
same story at once would check the same pairs twice. A job waiting for the
lock stays "queued". Jobs run in this process, so a restart interrupts them:
recover_interrupted_jobs() marks those failed on startup.
"""
import json
import logging
import threading
from collections import defaultdict
from typing import Dict, Optional

from sqlalchemy.orm import Session
from sqlalchemy.sql import func

from models import orm
from models.database import SessionLocal
from models.schemas import JobOut
from services.contradiction_store import scan
from services.ingest import delete_chapter, index_chapter

log = logging.getLogger(__name__)

SCAN_BATCH = 10          # pairs per scan round; progress updates between rounds
MAX_LLM_ERRORS = 10      # stop scanning after this many failed checks

_story_locks: Dict[int, threading.Lock] = defaultdict(threading.Lock)
_locks_guard = threading.Lock()

ACTIVE = ("queued", "running")


def _story_lock(story_id: int) -> threading.Lock:
    with _locks_guard:
        return _story_locks[story_id]


def create_job(db: Session, story_id: int, kind: str, chapter: Optional[orm.Chapter] = None) -> orm.Job:
    job = orm.Job(
        story_id=story_id, kind=kind, status="queued",
        chapter_id=chapter.id if chapter else None,
        chapter_number=chapter.number if chapter else None,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def has_active_job(db: Session, story_id: int) -> bool:
    return db.query(orm.Job).filter(
        orm.Job.story_id == story_id, orm.Job.status.in_(ACTIVE)
    ).first() is not None


def job_out(job: orm.Job) -> JobOut:
    return JobOut(
        id=job.id, story_id=job.story_id, kind=job.kind, status=job.status,
        stage=job.stage, stages=list(orm.JOB_STAGES[job.kind]),
        chapter_id=job.chapter_id, chapter_number=job.chapter_number,
        progress=json.loads(job.progress_json or "{}"), error=job.error,
        created_at=job.created_at, updated_at=job.updated_at, finished_at=job.finished_at,
    )


class _Tracker:
    """Writes a job's state in its own short sessions, so polls see it at once."""

    def __init__(self, job_id: int):
        self.job_id = job_id
        self.progress: Dict[str, int] = {}

    def update(self, **fields) -> None:
        with SessionLocal() as s:
            job = s.get(orm.Job, self.job_id)
            if job is None:          # story deleted meanwhile
                return
            for k, v in fields.items():
                setattr(job, k, v)
            job.progress_json = json.dumps(self.progress)
            if fields.get("status") in ("succeeded", "failed"):
                job.finished_at = func.now()
            s.commit()

    def stage(self, stage: str, counts: Dict[str, int]) -> None:
        self.progress.update(counts)
        self.update(stage=stage)


def _scan_rounds(db: Session, tracker: _Tracker, story_id: int,
                 chapter_number: Optional[int]) -> Optional[str]:
    """
    Scans in rounds of SCAN_BATCH until no unchecked pairs remain. Returns a
    warning if it had to stop early because LLM calls failed.
    """
    p = tracker.progress
    p.setdefault("pairs_checked", 0)
    p.setdefault("contradictions_found", 0)
    p.setdefault("llm_errors", 0)
    tracker.stage("contradictions", {})
    while True:
        result = scan(db, story_id, budget=SCAN_BATCH, chapter_number=chapter_number)
        p["pairs_checked"] += result["pairs_checked"]
        p["contradictions_found"] += len(result["new"])
        p["llm_errors"] += len(result["errors"])
        p["remaining"] = result["remaining"]
        tracker.update()
        if result["remaining"] <= 0:
            return None
        if (result["errors"] and result["pairs_checked"] == 0) or p["llm_errors"] >= MAX_LLM_ERRORS:
            log.warning("job %s: stopping scan: %s", tracker.job_id, result["errors"][:1])
            return (f"The contradiction check stopped early because the language model "
                    f"was unavailable. {result['remaining']} pairs are still unchecked: "
                    f"run Investigate again to continue.")


def run_chapter_job(job_id: int, run_scan: bool = True) -> None:
    """Indexes a stored chapter, then checks it for contradictions."""
    tracker = _Tracker(job_id)
    with SessionLocal() as db:
        job = db.get(orm.Job, job_id)
        if job is None:
            return
        story_id = job.story_id
        with _story_lock(story_id):
            chapter = db.get(orm.Chapter, job.chapter_id) if job.chapter_id else None
            if chapter is None:
                tracker.update(status="failed", error="The chapter was deleted before it was processed.")
                return
            tracker.update(status="running")
            number = chapter.number
            try:
                entities, facts = index_chapter(db, chapter, on_stage=tracker.stage)
            except Exception as e:
                log.exception("job %s: indexing chapter %s failed", job_id, chapter.id)
                try:
                    delete_chapter(db, chapter)
                except Exception:
                    log.exception("job %s: could not remove the failed chapter", job_id)
                tracker.update(status="failed", error=f"Reading the chapter failed: {e}")
                return
            tracker.progress.update(entities=len(entities), facts=facts)
            tracker.update()

            warning = None
            if run_scan:
                try:
                    warning = _scan_rounds(db, tracker, story_id, number)
                except Exception as e:
                    log.exception("job %s: scan failed", job_id)
                    db.rollback()
                    warning = f"The chapter was saved, but the contradiction check failed: {e}"
            tracker.update(status="succeeded", error=warning)


def run_scan_job(job_id: int) -> None:
    """Checks every unchecked candidate pair of the story ("Investigate")."""
    tracker = _Tracker(job_id)
    with SessionLocal() as db:
        job = db.get(orm.Job, job_id)
        if job is None:
            return
        with _story_lock(job.story_id):
            tracker.update(status="running")
            try:
                warning = _scan_rounds(db, tracker, job.story_id, job.chapter_number)
            except Exception as e:
                log.exception("job %s: scan failed", job_id)
                tracker.update(status="failed", error=f"The contradiction check failed: {e}")
                return
            if warning and tracker.progress["pairs_checked"] == 0:
                tracker.update(status="failed", error=warning)
            else:
                tracker.update(status="succeeded", error=warning)


INTERRUPTED = "Interrupted by a server restart."
INDEXING_STAGES = (None, "entities", "relationships", "facts")


def recover_interrupted_jobs() -> int:
    """
    On startup: jobs left queued/running belonged to a previous process and
    will never finish. Marks them failed. A chapter job interrupted before its
    indexing committed leaves an unindexed chapter: that chapter is deleted
    so the author can upload it again. Returns how many jobs were recovered.
    """
    with SessionLocal() as db:
        jobs = db.query(orm.Job).filter(orm.Job.status.in_(ACTIVE)).all()
        for job in jobs:
            if job.kind == "chapter" and job.stage in INDEXING_STAGES and job.chapter_id:
                chapter = db.get(orm.Chapter, job.chapter_id)
                if chapter is not None:
                    delete_chapter(db, chapter)
                    job = db.get(orm.Job, job.id)
                    job.error = INTERRUPTED + " The chapter wasn't saved: upload it again."
            job.error = job.error or INTERRUPTED
            job.status = "failed"
            job.finished_at = func.now()
        db.commit()
        return len(jobs)
