from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from models.database import get_db
from models import orm
from services.vector_store import search_story_facts
from pydantic import BaseModel
from typing import List

router = APIRouter()

class SearchResult(BaseModel):
    fact: str
    source_entity: str
    relation_type: str
    target_entity: str
    sentence: str
    similarity: float

class SearchResponse(BaseModel):
    story_id: int
    query: str
    results: List[SearchResult]

@router.get("/search/{story_id}", response_model=SearchResponse)
def search_story(
    story_id: int,
    q: str = Query(..., description="Natural language search query"),
    n: int = Query(5, description="Number of results to return"),
    db: Session = Depends(get_db)
):
    # verify story exists
    story = db.query(orm.Story).filter(orm.Story.id == story_id).first()
    if not story:
        raise HTTPException(status_code=404, detail="Story not found")

    results = search_story_facts(story_id, q, n_results=n)

    return SearchResponse(
        story_id=story_id,
        query=q,
        results=results
    )