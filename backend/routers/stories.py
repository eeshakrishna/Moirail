from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from models.database import get_db
from models.schemas import StoryBase
from models import orm
from typing import List
from services.vector_store import delete_story_facts

router = APIRouter()

@router.get("/stories", response_model=List[StoryBase])
def get_all_stories(db: Session = Depends(get_db)):
    stories = db.query(orm.Story).order_by(orm.Story.created_at.desc()).all()
    return stories

@router.get("/stories/{story_id}", response_model=StoryBase)
def get_story(story_id: int, db: Session = Depends(get_db)):
    story = db.query(orm.Story).filter(orm.Story.id == story_id).first()
    if not story:
        raise HTTPException(status_code=404, detail="Story not found")
    return story

@router.delete("/stories/{story_id}", status_code=204)
def delete_story(story_id: int, db: Session = Depends(get_db)):
    """
    Deletes a story and everything derived from it: entities, relationships
    and style profile (via ON DELETE CASCADE), plus its ChromaDB collection.
    """
    story = db.query(orm.Story).filter(orm.Story.id == story_id).first()
    if not story:
        raise HTTPException(status_code=404, detail="Story not found")

    db.delete(story)
    db.commit()

    # after the DB commit: if this fails we're left with orphaned vectors,
    # which are harmless, rather than a story whose facts are gone
    delete_story_facts(story_id)
