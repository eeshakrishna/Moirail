from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from models import orm
from models.database import get_db
from models.schemas import UploadResponse
from routers.common import read_upload_text
from services.ingest import add_chapter

router = APIRouter()


@router.post("/upload", response_model=UploadResponse)
async def upload_story(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """
    One-step upload: creates a story titled after the file, with the file as
    chapter 1. To add more chapters use POST /stories/{id}/chapters.
    """
    text = await read_upload_text(file)

    story = orm.Story(title=file.filename or "Untitled")
    db.add(story)
    db.flush()
    chapter, entities, facts = add_chapter(db, story, text, number=1, filename=file.filename)

    return UploadResponse(
        id=story.id,
        chapter_id=chapter.id,
        filename=file.filename,
        word_count=chapter.word_count,
        entities=entities,
        message=f"Saved story #{story.id} with {len(entities)} entities and {facts} facts embedded",
    )
