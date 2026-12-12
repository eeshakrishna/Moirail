"""
Turning chapter text into stored knowledge. Shared by the upload endpoints
and scripts/reindex.py so there is exactly one ingestion pipeline:

    text -> NER + sentences (one transformer pass) -> Postgres rows
         -> relationship + statement facts -> ChromaDB
"""
from typing import Callable, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session
from sqlalchemy.sql import func

from models import orm
from models.schemas import Entity
from services.graph_builder import extract_relationships, extract_statements
from services.nlp import analyze
from services.vector_store import delete_chapter_facts, embed_chapter_facts


def normalize_text(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


# Called as on_stage(stage, counts) when a real processing step starts.
StageCallback = Callable[[str, Dict[str, int]], None]


def _no_op(stage: str, counts: Dict[str, int]) -> None:
    pass


def _index_chapter(
    db: Session, chapter: orm.Chapter, on_stage: StageCallback = _no_op
) -> Tuple[List[Entity], int]:
    """Runs NLP on a chapter, stores entities/relationships, embeds facts."""
    on_stage("entities", {})
    entities, sentences = analyze(chapter.raw_text)

    on_stage("relationships", {"entities": len(entities), "sentences": len(sentences)})
    relationships = extract_relationships(chapter.raw_text, entities, sentences)
    statements = extract_statements(entities, sentences, relationships)

    for e in entities:
        db.add(orm.Entity(story_id=chapter.story_id, chapter_id=chapter.id,
                          text=e.text, label=e.label, start=e.start, end=e.end))
    for rel in relationships:
        db.add(orm.EntityRelationship(story_id=chapter.story_id, chapter_id=chapter.id, **rel))
    db.flush()

    on_stage("facts", {"relationships": len(relationships), "statements": len(statements)})
    facts = embed_chapter_facts(chapter.story_id, chapter.id, chapter.number, relationships, statements)
    return entities, facts


def create_chapter(
    db: Session,
    story: orm.Story,
    text: str,
    number: Optional[int] = None,
    title: Optional[str] = None,
    filename: Optional[str] = None,
) -> orm.Chapter:
    """
    Stores a chapter's text (not yet indexed) and commits. number defaults to
    the next one after the story's highest.
    """
    text = normalize_text(text)
    if number is None:
        number = max((c.number for c in story.chapters), default=0) + 1
    chapter = orm.Chapter(story_id=story.id, number=number, title=title, filename=filename,
                          raw_text=text, word_count=len(text.split()))
    db.add(chapter)
    story.updated_at = func.now()
    db.commit()
    db.refresh(chapter)
    return chapter


def index_chapter(
    db: Session, chapter: orm.Chapter, on_stage: StageCallback = _no_op
) -> Tuple[List[Entity], int]:
    """
    Indexes a stored chapter (NLP, rows, facts) and commits. On failure,
    rolls back and removes any facts already embedded, then re-raises.
    """
    try:
        entities, facts = _index_chapter(db, chapter, on_stage)
        db.commit()
        return entities, facts
    except Exception:
        db.rollback()
        delete_chapter_facts(chapter.story_id, chapter.id)
        raise


def add_chapter(
    db: Session,
    story: orm.Story,
    text: str,
    number: Optional[int] = None,
    title: Optional[str] = None,
    filename: Optional[str] = None,
) -> Tuple[orm.Chapter, List[Entity], int]:
    """
    Creates and indexes a chapter in one go (synchronous). If indexing
    fails, the chapter is deleted again, so nothing is left behind.
    """
    chapter = create_chapter(db, story, text, number, title, filename)
    try:
        entities, facts = index_chapter(db, chapter)
    except Exception:
        delete_chapter(db, chapter)
        raise
    db.refresh(chapter)
    return chapter, entities, facts


def delete_chapter(db: Session, chapter: orm.Chapter):
    """
    Deletes a chapter and everything derived from it: entities,
    relationships, contradiction checks and contradictions (DB cascade),
    plus its ChromaDB facts.
    """
    story_id, chapter_id = chapter.story_id, chapter.id
    db.delete(chapter)
    db.query(orm.Story).filter(orm.Story.id == story_id).update({"updated_at": func.now()})
    db.commit()
    delete_chapter_facts(story_id, chapter_id)


def reindex_chapter(db: Session, chapter: orm.Chapter) -> Tuple[List[Entity], int]:
    """
    Re-runs NLP on a stored chapter, replacing its entities, relationships
    and facts. For after an NER model change (e.g. the Session 8 fine-tuned
    model) or a migration. Its contradiction checks stay: the sentences are
    unchanged, so the verdicts still hold.
    """
    db.query(orm.Entity).filter(orm.Entity.chapter_id == chapter.id).delete()
    db.query(orm.EntityRelationship).filter(orm.EntityRelationship.chapter_id == chapter.id).delete()
    delete_chapter_facts(chapter.story_id, chapter.id)
    entities, facts = _index_chapter(db, chapter)
    db.commit()
    return entities, facts
