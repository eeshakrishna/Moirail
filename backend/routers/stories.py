from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from models.database import get_db
from models.schemas import StoryBase
from models import orm
from typing import List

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