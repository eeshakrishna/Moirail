"""Unit tests for the pure pipeline pieces: no database, no network."""
import pytest

from models.schemas import Entity
from services.contradiction import has_signal, pair_key, rule_based_prefilter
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


def test_pair_key_is_order_independent_and_chapter_aware():
    a = {"chapter_id": 1, "sentence": "Jon never left."}
    b = {"chapter_id": 2, "sentence": "Jon visited the South."}
    assert pair_key(a, b) == pair_key(b, a)
    # same sentences, but chapter 2 was replaced (new id): a new pair to check
    assert pair_key(a, b) != pair_key(a, {**b, "chapter_id": 3})
    # two facts from the same sentences are the same check
    assert pair_key({**a, "fact": "x"}, b) == pair_key({**a, "fact": "y"}, b)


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


def test_mid_line_fragments_are_merged_but_real_sentences_kept():
    # regression: the parser split "Last spring, Liora led a raid" into "Last" + "spring, ..."
    from services.nlp import merge_fragments
    text = "It rained.\nLast spring, Liora led a raid.\n"
    parser_output = [(0, 11, "It rained.\n"), (11, 15, "Last"), (16, 42, "spring, Liora led a raid.\n")]
    assert [s[2] for s in merge_fragments(text, parser_output)] == \
        ["It rained.\n", "Last spring, Liora led a raid.\n"]

    text = 'He said, "Wait." Then he left.\n\n'
    parser_output = [(0, 16, 'He said, "Wait."'), (17, 31, "Then he left.\n"), (31, 32, "\n")]
    assert [s[2] for s in merge_fragments(text, parser_output)] == ['He said, "Wait."', "Then he left.\n"]
