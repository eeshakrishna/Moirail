from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from models import orm
from models.database import get_db
from models.schemas import GraphResponse
from routers.common import get_story_or_404
from services.graph_builder import build_networkx_graph
from services.nlp import Entity as NLPEntity

router = APIRouter()


@router.get("/graph/{story_id}", response_model=GraphResponse)
def get_story_graph(
    story_id: int,
    up_to_chapter: Optional[int] = Query(None, ge=1, description="Only include chapters 1..N"),
    db: Session = Depends(get_db),
):
    """The story's knowledge graph, built from the entities and relationships stored at upload."""
    get_story_or_404(db, story_id)

    def scoped(query, model):
        query = query.filter(model.story_id == story_id)
        if up_to_chapter is not None:
            query = query.join(orm.Chapter, model.chapter_id == orm.Chapter.id) \
                         .filter(orm.Chapter.number <= up_to_chapter)
        return query

    entities = [
        NLPEntity(text=e.text, label=e.label, start=e.start, end=e.end)
        for e in scoped(db.query(orm.Entity), orm.Entity).all()
    ]

    # the same pair can appear in several chapters: merge, adding up weights
    merged = {}
    for r in scoped(db.query(orm.EntityRelationship), orm.EntityRelationship).all():
        key = (r.source_entity.lower(), r.target_entity.lower(), r.relation_type)
        if key in merged:
            merged[key]["weight"] += r.weight or 1.0
        else:
            merged[key] = {
                "source_entity": r.source_entity, "source_label": r.source_label,
                "target_entity": r.target_entity, "target_label": r.target_label,
                "relation_type": r.relation_type, "sentence": r.sentence or "",
                "weight": r.weight or 1.0,
            }

    return GraphResponse(story_id=story_id, **build_networkx_graph(entities, list(merged.values())))
