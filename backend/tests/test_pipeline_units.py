"""Unit tests for the pure pipeline pieces: no database, no network."""
import pytest

from models.schemas import Entity
from services.contradiction import deduplicate, has_signal, rule_based_prefilter
from services.graph_builder import extract_relationships, extract_statements
from services.llm import LLMError, _extract_json_object


# ── LLM output parsing ─────────────────────────────────────────────────────

@pytest.mark.parametrize("raw", [
    '{"a": 1}',
    '```json\n{"a": 1}\n```',
    'Sure! Here you go: {"a": 1} hope that helps',
])
def test_extract_json_object_tolerates_wrapping(raw):
    assert _extract_json_object(raw) == {"a": 1}


@pytest.mark.parametrize("raw", ["", "no json here", '{"a": 1'])
def test_extract_json_object_raises_on_garbage(raw):
    with pytest.raises(LLMError):
        _extract_json_object(raw)


# ── contradiction pre-filter ───────────────────────────────────────────────

def fact(text, sentence, *entities):
    return {"fact": text, "sentence": sentence, "entities": list(entities)}


def test_prefilter_needs_a_shared_entity():
    a = fact("Jon never left the Wall.", "Jon never left the Wall.", "Jon", "Wall")
    b = fact("Arya swam the bay.", "Arya swam the bay.", "Arya", "bay")
    assert not rule_based_prefilter(a, b)


def test_prefilter_passes_shared_entity_without_signal_words():
    # regression: the old keyword gate dropped this real contradiction
    a = fact("Tamsin is allergic to moonpetal.", "Tamsin is allergic to moonpetal.", "Tamsin")
    b = fact("Tamsin wore a moonpetal crown.", "Tamsin wore a moonpetal crown.", "Tamsin")
    assert rule_based_prefilter(a, b)


def test_prefilter_skips_facts_from_the_same_sentence():
    s = "Jon has never left the Wall and knows nothing of the South."
    a = fact("Jon ASSOCIATED_WITH Wall", s, "Jon", "Wall")
    b = fact("Jon ASSOCIATED_WITH South", s, "Jon", "South")
    assert not rule_based_prefilter(a, b)


def test_prefilter_entity_match_ignores_case():
    a = fact("x", "s1", "Jon Snow")
    b = fact("y", "s2", "jon snow")
    assert rule_based_prefilter(a, b)


def test_has_signal():
    assert has_signal("He never left.", "He left.")
    assert not has_signal("She wore a crown.", "She is allergic.")


def test_deduplicate_keeps_highest_confidence_per_sentence_pair():
    low = {"sentence_a": "A", "sentence_b": "B", "confidence": 0.86}
    high = {"sentence_a": "B", "sentence_b": "A", "confidence": 0.97}
    other = {"sentence_a": "A", "sentence_b": "C", "confidence": 0.9}
    result = deduplicate([low, high, other])
    assert len(result) == 2
    assert result[0] is high


# ── relationships and statements ───────────────────────────────────────────

TEXT = "Jon Snow visited King's Landing.\nArya Stark cannot swim.\nIt rained."
SENTENCES = [(0, 32, "Jon Snow visited King's Landing."),
             (33, 56, "Arya Stark cannot swim."),
             (57, 67, "It rained.")]
ENTITIES = [Entity(text="Jon Snow", label="PERSON", start=0, end=8),
            Entity(text="King's Landing", label="GPE", start=17, end=31),
            Entity(text="Arya Stark", label="PERSON", start=33, end=43)]


def test_relationships_from_entity_pairs():
    rels = extract_relationships(TEXT, ENTITIES, SENTENCES)
    assert [(r["source_entity"], r["target_entity"], r["sentence"]) for r in rels] == \
        [("Jon Snow", "King's Landing", "Jon Snow visited King's Landing.")]


def test_single_entity_sentence_becomes_a_statement():
    rels = extract_relationships(TEXT, ENTITIES, SENTENCES)
    statements = extract_statements(ENTITIES, SENTENCES, rels)
    assert statements == [{"entities": ["Arya Stark"], "labels": ["PERSON"],
                           "sentence": "Arya Stark cannot swim."}]


# ── sentence splitting (loads the real spaCy model) ────────────────────────

def test_newline_always_breaks_sentences():
    # regression: the parser merged these two lines into one sentence
    from services.nlp import split_sentences
    text = ("Arya Stark is terrified of water and cannot swim.\n"
            "Jon Snow has never left the Wall and knows nothing of the South.")
    sentences = [s[2].strip() for s in split_sentences(text)]
    assert sentences == ["Arya Stark is terrified of water and cannot swim.",
                         "Jon Snow has never left the Wall and knows nothing of the South."]
