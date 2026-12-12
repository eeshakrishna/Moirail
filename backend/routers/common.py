"""Helpers shared by the routers."""
from collections import Counter

from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Session

from models import orm
from models.schemas import ChapterSummary, StoryDetail, StorySummary
from services.jobs import ACTIVE, has_active_job, job_out
from services.nlp import extract_text_from_docx

ALLOWED_TYPES = {
    "text/plain",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
MAX_FILE_SIZE = 5 * 1024 * 1024


def get_story_or_404(db: Session, story_id: int) -> orm.Story:
    story = db.query(orm.Story).filter(orm.Story.id == story_id).first()
    if not story:
        raise HTTPException(status_code=404, detail="Story not found")
    return story


def get_chapter_or_404(db: Session, story_id: int, number: int) -> orm.Chapter:
    chapter = db.query(orm.Chapter).filter(
        orm.Chapter.story_id == story_id, orm.Chapter.number == number
    ).first()
    if not chapter:
        raise HTTPException(status_code=404, detail=f"Story {story_id} has no chapter {number}")
    return chapter


def ensure_idle(db: Session, story_id: int) -> None:
    """409 while a job is running, for changes that would pull data from under it."""
    if has_active_job(db, story_id):
        raise HTTPException(
            status_code=409,
            detail="This story is being processed. Try again when its current job finishes.",
        )


async def read_upload_text(file: UploadFile) -> str:
    """Validates an uploaded .txt/.docx and returns its text."""
    if file.content_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=400, detail="Only .txt and .docx files supported")
    contents = await file.read()
    if len(contents) > MAX_FILE_SIZE:
        raise HTTPException(status_code=400, detail="File too large. Max 5MB")
    if file.content_type == "text/plain":
        try:
            text = contents.decode("utf-8")
        except UnicodeDecodeError:
            raise HTTPException(status_code=400, detail="Text file must be UTF-8 encoded")
    else:
        text = extract_text_from_docx(contents)
    if not text.strip():
        raise HTTPException(status_code=400, detail="File appears to be empty")
    return text


def story_summary(story: orm.Story, detail: bool = False):
    counts = Counter(c.status for c in story.contradictions)
    fields = dict(
        id=story.id,
        title=story.title,
        created_at=story.created_at,
        updated_at=story.updated_at,
        chapter_count=len(story.chapters),
        word_count=sum(c.word_count for c in story.chapters),
        contradiction_counts={s: counts.get(s, 0) for s in orm.CONTRADICTION_STATUSES},
        latest_job=job_out(story.jobs[0]) if story.jobs else None,   # newest first
    )
    if detail:
        return StoryDetail(
            **fields,
            chapters=[ChapterSummary.model_validate(c) for c in story.chapters],
            active_jobs=[job_out(j) for j in story.jobs if j.status in ACTIVE],
        )
    return StorySummary(**fields)
