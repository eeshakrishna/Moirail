from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from models.database import get_db
from models.schemas import GraphResponse
from models import orm
from services.graph_builder import extract_relationships, build_networkx_graph
from services.nlp import Entity as NLPEntity

router = APIRouter()

@router.get("/graph/{story_id}", response_model=GraphResponse)
def get_story_graph(story_id: int, db: Session = Depends(get_db)):

    # fetch story
    story = db.query(orm.Story).filter(orm.Story.id == story_id).first()
    if not story:
        raise HTTPException(status_code=404, detail="Story not found")

    # convert ORM entities to schema entities
    entities = [
        NLPEntity(
            text=e.text,
            label=e.label,
            start=e.start,
            end=e.end
        )
        for e in story.entities
    ]

    # check if relationships already exist in DB
    existing_rels = db.query(orm.EntityRelationship)\
        .filter(orm.EntityRelationship.story_id == story_id).all()

    if existing_rels:
        # use cached relationships
        relationships = [
            {
                "source_entity": r.source_entity,
                "source_label": r.source_label,
                "target_entity": r.target_entity,
                "target_label": r.target_label,
                "relation_type": r.relation_type,
                "sentence": r.sentence,
                "weight": r.weight
            }
            for r in existing_rels
        ]
    else:
        # build and cache relationships
        relationships = extract_relationships(story.raw_text, entities)

        for rel in relationships:
            db_rel = orm.EntityRelationship(
                story_id=story_id,
                source_entity=rel["source_entity"],
                source_label=rel["source_label"],
                target_entity=rel["target_entity"],
                target_label=rel["target_label"],
                relation_type=rel["relation_type"],
                sentence=rel["sentence"],
                weight=rel["weight"]
            )
            db.add(db_rel)
        db.commit()

    # build NetworkX graph
    graph = build_networkx_graph(entities, relationships)

    return GraphResponse(
        story_id=story_id,
        **graph
    )