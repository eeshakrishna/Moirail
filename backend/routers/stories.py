"""Stories and their chapters (Session 9)."""
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from models import orm
from models.database import get_db
from models.schemas import (
    ChapterDetail, ChapterSummary, ChapterUploadResponse, StoryCreate, StoryDetail, StorySummary
)
from routers.common import get_chapter_or_404, get_story_or_404, read_upload_text, story_summary
from services.ingest import add_chapter, delete_chapter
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
    db.delete(story)
    db.commit()
    # after the DB commit: if this fails we're left with orphaned vectors,
    # which are harmless, rather than a story whose facts are gone
    delete_story_facts(story_id)


@router.post("/stories/{story_id}/chapters", response_model=ChapterUploadResponse, status_code=201)
async def upload_chapter(
    story_id: int,
    file: UploadFile = File(...),
    number: Optional[int] = Form(None, ge=1, description="Defaults to the next chapter number"),
    title: Optional[str] = Form(None),
    replace: bool = Query(False, description="Replace an existing chapter with this number"),
    db: Session = Depends(get_db),
):
    """
    Uploads a chapter: NER, relationships and facts. Contradictions aren't
    checked here: call POST /stories/{id}/contradictions/scan?chapter=N,
    which checks the new chapter against itself and earlier chapters.
    Replacing a chapter drops its old contradictions and checks, so the new
    text gets checked from scratch.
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
            delete_chapter(db, existing)
            db.refresh(story)

    chapter, entities, facts = add_chapter(
        db, story, text, number=number, title=title, filename=file.filename
    )
    return ChapterUploadResponse(
        story_id=story_id,
        chapter=ChapterSummary.model_validate(chapter),
        entities=entities,
        facts_embedded=facts,
        message=f"Saved chapter {chapter.number} with {len(entities)} entities and {facts} facts embedded",
    )


@router.get("/stories/{story_id}/chapters/{number}", response_model=ChapterDetail)
def get_chapter(story_id: int, number: int, db: Session = Depends(get_db)):
    get_story_or_404(db, story_id)
    return get_chapter_or_404(db, story_id, number)


@router.delete("/stories/{story_id}/chapters/{number}", status_code=204)
def remove_chapter(story_id: int, number: int, db: Session = Depends(get_db)):
    """Deletes a chapter, its entities, facts, and any contradictions involving it."""
    get_story_or_404(db, story_id)
    delete_chapter(db, get_chapter_or_404(db, story_id, number))
