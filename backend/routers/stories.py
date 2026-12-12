"""Stories and their chapters (Session 9)."""
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from models import orm
from models.database import get_db
from models.schemas import (
    ChapterDetail, ChapterSummary, ChapterUploadResponse, JobOut, StoryCreate, StoryDetail,
    StorySummary,
)
from routers.common import (
    ensure_idle, get_chapter_or_404, get_story_or_404, read_upload_text, story_summary
)
from services.ingest import create_chapter, delete_chapter
from services.jobs import ACTIVE, create_job, job_out, run_chapter_job, run_scan_job
from services.vector_store import delete_story_facts

router = APIRouter()


@router.post("/stories", response_model=StoryDetail, status_code=201)
def create_story(payload: StoryCreate, db: Session = Depends(get_db)):
    """Creates an empty story (a book or world). Add chapters to it next."""
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Title can't be empty")
    story = orm.Story(title=title)
    db.add(story)
    db.commit()
    db.refresh(story)
    return story_summary(story, detail=True)


@router.get("/stories", response_model=List[StorySummary])
def get_all_stories(db: Session = Depends(get_db)):
    stories = db.query(orm.Story).order_by(orm.Story.updated_at.desc()).all()
    return [story_summary(s) for s in stories]


@router.get("/stories/{story_id}", response_model=StoryDetail)
def get_story(story_id: int, db: Session = Depends(get_db)):
    return story_summary(get_story_or_404(db, story_id), detail=True)


@router.delete("/stories/{story_id}", status_code=204)
def delete_story(story_id: int, db: Session = Depends(get_db)):
    """
    Deletes a story and everything derived from it: chapters, entities,
    relationships, contradictions and style profile (via ON DELETE CASCADE),
    plus its ChromaDB collection.
    """
    story = get_story_or_404(db, story_id)
    ensure_idle(db, story_id)
    db.delete(story)
    db.commit()
    # after the DB commit: if this fails we're left with orphaned vectors,
    # which are harmless, rather than a story whose facts are gone
    delete_story_facts(story_id)


@router.post("/stories/{story_id}/chapters", response_model=ChapterUploadResponse, status_code=202)
async def upload_chapter(
    story_id: int,
    background: BackgroundTasks,
    file: UploadFile = File(...),
    number: Optional[int] = Form(None, ge=1, description="Defaults to the next chapter number"),
    title: Optional[str] = Form(None),
    replace: bool = Query(False, description="Replace an existing chapter with this number"),
    scan: bool = Query(True, description="Check the chapter for contradictions after indexing"),
    db: Session = Depends(get_db),
):
    """
    Stores a chapter and returns at once with a job. The job then finds
    entities, maps relationships, stores facts and (unless scan=false)
    checks the chapter against itself and earlier chapters. Poll
    GET /jobs/{id} for its stages. If indexing fails the chapter is removed
    again. Replacing a chapter drops its old contradictions and checks, so
    the new text gets checked from scratch.
    """
    story = get_story_or_404(db, story_id)
    text = await read_upload_text(file)

    if number is not None:
        existing = next((c for c in story.chapters if c.number == number), None)
        if existing and not replace:
            raise HTTPException(
                status_code=409,
                detail=f"Chapter {number} already exists. Pass ?replace=true to replace it."
            )
        if existing:
            ensure_idle(db, story_id)
            delete_chapter(db, existing)
            db.refresh(story)

    chapter = create_chapter(db, story, text, number=number, title=title, filename=file.filename)
    job = create_job(db, story_id, "chapter", chapter)
    background.add_task(run_chapter_job, job.id, scan)
    return ChapterUploadResponse(
        story_id=story_id,
        chapter=ChapterSummary.model_validate(chapter),
        job=job_out(job),
        message=f"Stored chapter {chapter.number}; processing it as job {job.id}",
    )


@router.get("/stories/{story_id}/chapters/{number}", response_model=ChapterDetail)
def get_chapter(story_id: int, number: int, db: Session = Depends(get_db)):
    get_story_or_404(db, story_id)
    return get_chapter_or_404(db, story_id, number)


@router.delete("/stories/{story_id}/chapters/{number}", status_code=204)
def remove_chapter(story_id: int, number: int, db: Session = Depends(get_db)):
    """Deletes a chapter, its entities, facts, and any contradictions involving it."""
    get_story_or_404(db, story_id)
    ensure_idle(db, story_id)
    delete_chapter(db, get_chapter_or_404(db, story_id, number))


# ── jobs ───────────────────────────────────────────────────────────────────

@router.post("/stories/{story_id}/investigate", response_model=JobOut, status_code=202)
def investigate(
    story_id: int,
    background: BackgroundTasks,
    chapter: Optional[int] = Query(None, ge=1, description="Only pairs involving this chapter"),
    db: Session = Depends(get_db),
):
    """
    Starts a background scan that checks every not-yet-checked candidate
    pair (in rounds, reporting pairs checked and left). Use it to finish a
    scan that stopped early, or after adding chapters with scan=false.
    """
    get_story_or_404(db, story_id)
    if chapter is not None:
        get_chapter_or_404(db, story_id, chapter)
    job = create_job(db, story_id, "scan")
    job.chapter_number = chapter
    db.commit()
    background.add_task(run_scan_job, job.id)
    return job_out(job)


@router.get("/stories/{story_id}/jobs", response_model=List[JobOut])
def list_jobs(
    story_id: int,
    active: bool = Query(False, description="Only queued and running jobs"),
    limit: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """The story's jobs, newest first."""
    get_story_or_404(db, story_id)
    q = db.query(orm.Job).filter(orm.Job.story_id == story_id)
    if active:
        q = q.filter(orm.Job.status.in_(ACTIVE))
    return [job_out(j) for j in q.order_by(orm.Job.id.desc()).limit(limit)]


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(orm.Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job_out(job)
