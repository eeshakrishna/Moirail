from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from models.database import get_db
from routers.common import get_story_or_404
from services.vector_store import search_story_facts

router = APIRouter()


class SearchResult(BaseModel):
    fact: str
    source_entity: str
    relation_type: str
    target_entity: str
    entities: List[str]
    sentence: str
    chapter_number: Optional[int] = None
    similarity: float


class SearchResponse(BaseModel):
    story_id: int
    query: str
    results: List[SearchResult]


@router.get("/search/{story_id}", response_model=SearchResponse)
def search_story(
    story_id: int,
    q: str = Query(..., description="Natural language search query"),
    n: int = Query(5, ge=1, le=50, description="Number of results to return"),
    db: Session = Depends(get_db)
):
    get_story_or_404(db, story_id)
    return SearchResponse(story_id=story_id, query=q, results=search_story_facts(story_id, q, n_results=n))
