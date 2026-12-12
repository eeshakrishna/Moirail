"""
Contradictions: stored, reviewable, and found incrementally.

    POST  /stories/{id}/contradictions/scan    run a batch of LLM checks
    GET   /stories/{id}/contradictions         stored results (no LLM calls, instant)
    GET   /stories/{id}/contradictions/stats   counts, per-chapter density, timeline
    PATCH /contradictions/{cid}                status / accept-reject the suggestion
    POST  /contradictions/{cid}/recommendation regenerate the suggestion
"""
from collections import Counter, defaultdict
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from models import orm
from models.database import get_db
from models.schemas import (
    ChapterStats, ContradictionList, ContradictionOut, ContradictionStats,
    ContradictionStatus, ContradictionUpdate, ScanResponse, TimelinePoint
)
from routers.common import ensure_idle, get_chapter_or_404, get_story_or_404
from services import contradiction_store

router = APIRouter()


def to_out(c: orm.Contradiction) -> ContradictionOut:
    a, b = c.chapter_a.number, c.chapter_b.number
    label = f"Chapter {a}" if a == b else f"Chapter {a} vs Chapter {b}"
    return ContradictionOut(
        id=c.id, story_id=c.story_id, chapter_a=a, chapter_b=b, label=label,
        title=c.title or (c.shared_entities or "Contradiction").split(", ")[0],
        category=c.category or "other",
        sentence_a=c.sentence_a, sentence_b=c.sentence_b, fact_a=c.fact_a, fact_b=c.fact_b,
        shared_entities=c.shared_entities, confidence=c.confidence, reason=c.reason,
        severity=c.severity, similarity=c.similarity, status=c.status,
        fix_suggestion=c.fix_suggestion, plot_direction=c.plot_direction,
        recommendation_error=c.recommendation_error, suggestion_status=c.suggestion_status,
        detected_at=c.detected_at, updated_at=c.updated_at, resolved_at=c.resolved_at,
    )


def get_contradiction_or_404(db: Session, contradiction_id: int) -> orm.Contradiction:
    c = db.query(orm.Contradiction).filter(orm.Contradiction.id == contradiction_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Contradiction not found")
    return c


@router.post("/stories/{story_id}/contradictions/scan", response_model=ScanResponse)
def scan_contradictions(
    story_id: int,
    budget: int = Query(20, ge=1, le=100, description="Most LLM checks to run in this call"),
    chapter: Optional[int] = Query(None, ge=1, description="Only check this chapter against itself and earlier chapters"),
    db: Session = Depends(get_db),
):
    """
    Checks up to `budget` sentence pairs that haven't been checked before and
    stores the results. Call again while `remaining` > 0 to continue.
    """
    get_story_or_404(db, story_id)
    ensure_idle(db, story_id)
    if chapter is not None:
        get_chapter_or_404(db, story_id, chapter)

    result = contradiction_store.scan(db, story_id, budget=budget, chapter_number=chapter)

    if result["errors"] and result["pairs_checked"] == 0:
        raise HTTPException(
            status_code=502,
            detail=f"All {len(result['errors'])} LLM contradiction checks failed. "
                   f"First error: {result['errors'][0]}"
        )
    return ScanResponse(
        story_id=story_id, chapter=chapter,
        pairs_checked=result["pairs_checked"], llm_errors=len(result["errors"]),
        remaining=result["remaining"],
        new_contradictions=[to_out(c) for c in result["new"]],
    )


@router.get("/stories/{story_id}/contradictions", response_model=ContradictionList)
def list_contradictions(
    story_id: int,
    status: Optional[List[ContradictionStatus]] = Query(None, description="Filter; repeatable"),
    chapter: Optional[int] = Query(None, ge=1, description="Only contradictions involving this chapter"),
    db: Session = Depends(get_db),
):
    """Stored contradictions, most confident first. Runs no LLM calls."""
    story = get_story_or_404(db, story_id)
    counts = Counter(c.status for c in story.contradictions)

    query = db.query(orm.Contradiction).filter(orm.Contradiction.story_id == story_id)
    if status:
        query = query.filter(orm.Contradiction.status.in_(status))
    items = [to_out(c) for c in query.order_by(orm.Contradiction.confidence.desc(),
                                                orm.Contradiction.id).all()]
    if chapter is not None:
        items = [c for c in items if chapter in (c.chapter_a, c.chapter_b)]

    return ContradictionList(
        story_id=story_id,
        counts={s: counts.get(s, 0) for s in orm.CONTRADICTION_STATUSES},
        contradictions=items,
    )


@router.get("/stories/{story_id}/contradictions/stats", response_model=ContradictionStats)
def contradiction_stats(story_id: int, db: Session = Depends(get_db)):
    """
    Progress over time and contradiction density per chapter (Sessions 9/10
    dashboard): a falling open count means the writer is fixing things.
    """
    story = get_story_or_404(db, story_id)
    contradictions = story.contradictions
    by_status = Counter(c.status for c in contradictions)

    per_chapter = Counter()
    for c in contradictions:
        if c.status != "ignored":
            for number in {c.chapter_a.number, c.chapter_b.number}:
                per_chapter[number] += 1

    timeline = defaultdict(lambda: {"detected": 0, "resolved": 0})
    for c in contradictions:
        if c.detected_at:
            timeline[c.detected_at.date()]["detected"] += 1
        if c.resolved_at:
            timeline[c.resolved_at.date()]["resolved"] += 1

    pairs_checked = db.query(func.count(orm.ContradictionCheck.id)) \
        .filter(orm.ContradictionCheck.story_id == story_id).scalar()

    return ContradictionStats(
        story_id=story_id,
        by_status={s: by_status.get(s, 0) for s in orm.CONTRADICTION_STATUSES},
        open=by_status.get("detected", 0) + by_status.get("confirmed", 0),
        pairs_checked=pairs_checked,
        by_chapter=[
            ChapterStats(
                number=ch.number, title=ch.title, word_count=ch.word_count,
                contradictions=per_chapter.get(ch.number, 0),
                per_1k_words=round(1000 * per_chapter.get(ch.number, 0) / ch.word_count, 2)
                if ch.word_count else 0.0,
            )
            for ch in story.chapters
        ],
        timeline=[TimelinePoint(day=d, **v) for d, v in sorted(timeline.items())],
    )


@router.patch("/contradictions/{contradiction_id}", response_model=ContradictionOut)
def update_contradiction(contradiction_id: int, payload: ContradictionUpdate, db: Session = Depends(get_db)):
    """
    Set the review status (detected / confirmed / resolved / ignored) and/or
    accept or reject the Story Coach suggestion.
    """
    c = get_contradiction_or_404(db, contradiction_id)
    if payload.status is None and payload.suggestion_status is None:
        raise HTTPException(status_code=400, detail="Nothing to update")
    if payload.status is not None and payload.status != c.status:
        c.status = payload.status
        c.resolved_at = func.now() if payload.status == "resolved" else None
    if payload.suggestion_status is not None:
        if payload.suggestion_status != "pending" and not c.fix_suggestion:
            raise HTTPException(status_code=409, detail="There is no suggestion to accept or reject yet")
        c.suggestion_status = payload.suggestion_status
    db.commit()
    db.refresh(c)
    return to_out(c)


@router.post("/contradictions/{contradiction_id}/recommendation", response_model=ContradictionOut)
def regenerate_recommendation(contradiction_id: int, db: Session = Depends(get_db)):
    """Generates a fresh fix suggestion and plot direction (resets accept/reject to pending)."""
    c = get_contradiction_or_404(db, contradiction_id)
    contradiction_store.recommend(db, c)
    if c.recommendation_error:
        error = c.recommendation_error
        db.rollback()  # keep the previous suggestion rather than replacing it with nothing
        raise HTTPException(status_code=502, detail=f"Could not generate a suggestion: {error}")
    db.commit()
    db.refresh(c)
    return to_out(c)
