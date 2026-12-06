from fastapi import APIRouter, UploadFile, File, HTTPException, Depends
from sqlalchemy.orm import Session
from services.nlp import analyze, extract_text_from_docx
from models.schemas import UploadResponse
from models.database import get_db
from models import orm
from services.graph_builder import extract_relationships, extract_statements
from services.vector_store import embed_story_facts

router = APIRouter()

ALLOWED_TYPES = [
    "text/plain",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
]
MAX_FILE_SIZE = 5 * 1024 * 1024

@router.post("/upload", response_model=UploadResponse)
async def upload_story(
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    if file.content_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=400, detail="Only .txt and .docx files supported")

    contents = await file.read()

    if len(contents) > MAX_FILE_SIZE:
        raise HTTPException(status_code=400, detail="File too large. Max 5MB")

    if file.content_type == "text/plain":
        text = contents.decode("utf-8")
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    else:
        text = extract_text_from_docx(contents)

    if not text.strip():
        raise HTTPException(status_code=400, detail="File appears to be empty")

    # NLP: one pass of the transformer gives both entities and sentences
    entities, sentences = analyze(text)
    word_count = len(text.split())

    # save story
    db_story = orm.Story(
        filename=file.filename,
        raw_text=text,
        word_count=word_count
    )
    db.add(db_story)
    db.flush()

    # save entities
    for entity in entities:
        db_entity = orm.Entity(
            story_id=db_story.id,
            text=entity.text,
            label=entity.label,
            start=entity.start,
            end=entity.end
        )
        db.add(db_entity)

    # extract and save relationships
    relationships = extract_relationships(text, entities, sentences)

    for rel in relationships:
        db_rel = orm.EntityRelationship(
            story_id=db_story.id,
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
    db.refresh(db_story)

    # embed facts into ChromaDB
    statements = extract_statements(entities, sentences, relationships)
    facts_embedded = embed_story_facts(db_story.id, relationships, statements)

    return UploadResponse(
        id=db_story.id,
        filename=file.filename,
        word_count=word_count,
        entities=entities,
        message=f"Saved story #{db_story.id} with {len(entities)} entities and {facts_embedded} facts embedded"
    )