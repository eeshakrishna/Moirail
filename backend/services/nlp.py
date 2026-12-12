import threading

import spacy
from spacy.language import Language
from models.schemas import Entity
from typing import List, Tuple


@Language.component("newline_sentencizer")
def newline_sentencizer(doc):
    """
    Forces a sentence break after every line break.

    The parser decides sentence boundaries from context and sometimes merges
    two lines into one sentence ("...cannot swim.\\nJon Snow has never left
    the Wall..."). Relationships and facts are built per sentence, so a merged
    sentence links entities that have nothing to do with each other and
    produces false contradictions. Stories are written line by line or
    paragraph by paragraph, so a newline is always a safe place to break.
    The parser keeps these preset boundaries and only adds its own within lines.
    """
    for i, token in enumerate(doc[:-1]):
        if token.is_space and "\n" in token.text:
            doc[i + 1].is_sent_start = True
            # keep the newline itself attached to the sentence before it,
            # otherwise the parser may make it an empty sentence of its own
            if i > 0:
                token.is_sent_start = False
    return doc


# Load once at startup, not on every request. Shared by graph_builder so the
# transformer model is only held in memory once.
nlp = spacy.load("en_core_web_trf")
nlp.add_pipe("newline_sentencizer", before="parser")

# Background jobs can index several chapters at once. One pipeline run at a
# time keeps memory predictable and avoids relying on thread safety of the
# transformer model.
_nlp_lock = threading.Lock()


# A sentence as (start_char, end_char, text). Plain tuples, so callers that
# only need boundaries don't depend on spaCy objects.
Sentence = Tuple[int, int, str]


SENTENCE_END = tuple('.!?…"\'”’)]:;')


def merge_fragments(text: str, sentences: List[Sentence]) -> List[Sentence]:
    """
    Repairs parser splits in the middle of a line. The parser sometimes cuts
    "Last spring, Liora led a raid..." into "Last" + "spring, Liora...". A
    piece that has no closing punctuation and doesn't end at a line break
    isn't a real sentence, so it's joined to the next one. (spaCy won't let
    boundaries change after parsing, so this works on the character spans.)
    """
    merged: List[Sentence] = []
    pending_start = None
    for i, (start, end, _) in enumerate(sentences):
        if pending_start is not None:
            start = pending_start
            pending_start = None
        piece = text[start:end]
        is_last = i == len(sentences) - 1
        if not is_last and "\n" not in piece and not piece.rstrip().endswith(SENTENCE_END):
            pending_start = start
            continue
        if piece.strip():  # skip whitespace-only "sentences"
            merged.append((start, end, piece))
    return merged


def analyze(text: str) -> Tuple[List[Entity], List[Sentence]]:
    """Runs the pipeline once and returns entities and sentence boundaries."""
    with _nlp_lock:
        doc = nlp(text)
    entities = [
        Entity(text=ent.text, label=ent.label_, start=ent.start_char, end=ent.end_char)
        for ent in doc.ents
    ]
    sentences = merge_fragments(text, [(s.start_char, s.end_char, s.text) for s in doc.sents])
    return entities, sentences


def split_sentences(text: str) -> List[Sentence]:
    return analyze(text)[1]


def extract_entities(text: str) -> List[Entity]:
    return analyze(text)[0]


def extract_text_from_docx(file_bytes: bytes) -> str:
    import io
    from docx import Document
    doc = Document(io.BytesIO(file_bytes))
    return "\n".join([para.text for para in doc.paragraphs if para.text.strip()])
