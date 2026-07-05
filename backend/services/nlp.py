import spacy
from models.schemas import Entity
from typing import List

# Load once at startup — not on every request
nlp = spacy.load("en_core_web_trf")

def extract_entities(text: str) -> List[Entity]:
    doc = nlp(text)
    entities = []
    for ent in doc.ents:
        entities.append(Entity(
            text=ent.text,
            label=ent.label_,
            start=ent.start_char,
            end=ent.end_char
        ))
    return entities

def extract_text_from_docx(file_bytes: bytes) -> str:
    import io
    from docx import Document
    doc = Document(io.BytesIO(file_bytes))
    return "\n".join([para.text for para in doc.paragraphs if para.text.strip()])