import asyncio
import os
import hashlib
from typing import Dict, List, Optional

from services.llm import MAX_CONCURRENT_CALLS, LLMError, chat_json
from services.vector_store import get_all_facts, nearest_facts

# The contradiction check is the core classifier, so it runs on the larger
# model. On the fixtures (scripts/eval_contradictions.py) gpt-oss-20b scored
# precision 0.77 / recall 1.00; gpt-oss-120b scored 1.00 / 1.00. It also has
# its own rate-limit budget, separate from the 20b model used elsewhere.
CLASSIFIER_MODEL = os.getenv("GROQ_CLASSIFIER_MODEL", "openai/gpt-oss-120b")

CONTRADICTION_PROMPT = """You are a narrative consistency checker.

Below are two statements taken word for word from the same story. Both mention: {shared}.
Decide whether they contradict each other.

Statement A: {sentence_a}
Statement B: {sentence_b}

Rules:
- A contradiction means the two statements cannot both be true about the same entity
- "Jon Snow never left the Wall" vs "Jon Snow visited King's Landing" = contradiction
- "Arya fears water and cannot swim" vs "Arya swam across a bay" = contradiction
- Statements that could both be true at once are NOT contradictions
- Judge only what the statements actually say; do not assume extra facts

If it is a contradiction, also give:
- title: 3 to 7 words naming the inconsistency, e.g. "Jon's travels contradict his oath"
- category, exactly one of:
    location     where someone or something is, or has been
    timeline     when things happen, their order, ages, alive or dead
    ability      skills, powers, fears, physical limits (can / cannot)
    relationship family, allegiance, loyalty, who knows whom
    character    identity, appearance, personality, background
    world_rule   how magic, society or the world works
    object       items and artifacts: who has them, what they are
    other        anything else

Respond with ONLY valid JSON, no markdown, no explanation:
{{"is_contradiction": true or false, "confidence": 0.0 to 1.0, "reason": "one sentence", "severity": "low" or "medium" or "high", "title": "short title or empty", "category": "one category or empty"}}"""

CATEGORIES = ("location", "timeline", "ability", "relationship", "character",
              "world_rule", "object", "other")

# Words that often show up in contradictory statements. These only set the
# ORDER in which candidate pairs are checked when there are more than
# max_pairs. They don't filter: a hard keyword gate missed real
# contradictions worded differently ("allergic to moonpetal" vs "wore a
# moonpetal crown", "died" vs "greeted the recruits").
CONTRADICTION_SIGNALS = [
    "never", "always", "cannot", "can't", "impossible",
    "terrified", "afraid", "fear", "only", "first", "last",
    "dead", "alive", "killed", "born", "left", "stayed",
    "visited", "swam", "flew", "commanded", "led", "ruled"
]


def _entity_names(fact: Dict) -> Dict[str, str]:
    """The entities a fact mentions, from its ChromaDB metadata: lowercased name -> original."""
    names = fact.get("entities") or [fact.get("source_entity", ""), fact.get("target_entity", "")]
    return {e.strip().lower(): e.strip() for e in names if e and e.strip()}


def _entities(fact: Dict) -> set:
    return set(_entity_names(fact))


def shared_entities(fact_a: Dict, fact_b: Dict) -> List[str]:
    a, b = _entity_names(fact_a), _entity_names(fact_b)
    return [a[k] for k in a if k in b]


def same_entity_check(fact_a: Dict, fact_b: Dict) -> bool:
    """Do these two facts share at least one entity? If not, they can't contradict."""
    return bool(_entities(fact_a) & _entities(fact_b))


def rule_based_prefilter(fact_a: Dict, fact_b: Dict) -> bool:
    """
    Fast check before calling the LLM. Returns True if the pair is worth
    checking. Removes pairs that can't contradict, without any API call.
    """
    text_a = fact_a["fact"].lower()
    text_b = fact_b["fact"].lower()

    if text_a == text_b:
        return False

    # Facts taken from the same sentence aren't independent claims. One
    # sentence gives several entity-pair facts, and comparing them only
    # tests the auto-generated relation labels against each other.
    if fact_a.get("sentence") and fact_a.get("sentence") == fact_b.get("sentence"):
        return False

    return same_entity_check(fact_a, fact_b)


def has_signal(text_a: str, text_b: str) -> bool:
    text = (text_a + " " + text_b).lower()
    return any(w in text for w in CONTRADICTION_SIGNALS)


def check_contradiction_sync(sentence_a: str, sentence_b: str, shared: str) -> Dict:
    """
    Single LLM contradiction check on the original sentences. Raises LLMError
    if the call fails. We send sentences, not fact strings: the relation labels
    in a fact are rule-generated and can misstate the text. For example, "knows
    nothing of the South" becomes "ASSOCIATED_WITH South", which led the LLM
    to flag contradictions the story doesn't contain.
    """
    result = chat_json(
        CONTRADICTION_PROMPT.format(sentence_a=sentence_a, sentence_b=sentence_b, shared=shared),
        max_tokens=220,
        temperature=0.1,
        model=CLASSIFIER_MODEL
    )
    category = str(result.get("category") or "").strip().lower().replace(" ", "_")
    return {
        "is_contradiction": bool(result.get("is_contradiction", False)),
        "confidence":       float(result.get("confidence", 0.0)),
        "reason":           str(result.get("reason", "")),
        "severity":         str(result.get("severity", "low")),
        "title":            str(result.get("title") or "").strip()[:120],
        "category":         category if category in CATEGORIES else "other",
    }


def pair_key(fact_a: Dict, fact_b: Dict) -> str:
    """
    Stable id for a sentence pair, independent of order. The LLM only ever
    sees the two sentences, so every fact pair drawn from the same two
    sentences is the same check. That makes this the unit we store and
    never repeat. The chapter id is included so a replaced chapter (new id)
    gets checked again.
    """
    parts = sorted(f"{f.get('chapter_id')}{f.get('sentence', '')}" for f in (fact_a, fact_b))
    return hashlib.sha1("".join(parts).encode("utf-8")).hexdigest()


def find_candidates(
    story_id: int,
    chapter_number: Optional[int] = None,
    similarity_threshold: float = 0.35,
    top_k: int = 4,
) -> List[Dict]:
    """
    Stages 1 and 2 over EVERY fact in the story. Returns candidate sentence
    pairs, most promising first (pairs with signal words, then by similarity).

    chapter_number limits the check to "this chapter against itself and
    everything before it" (Session 9): only pairs with at least one sentence
    in that chapter, and none from later chapters. Neighbours are searched
    FROM every fact in chapters <= N, not just from chapter N: nearest-
    neighbour isn't symmetric, so an earlier sentence can have a new one
    among its nearest matches without the reverse being true.
    """
    facts = get_all_facts(story_id, with_embeddings=True)
    sources = [f for f in facts if chapter_number is None or f["chapter_number"] <= chapter_number]

    # ── Stage 1: vector similarity (one batched query) ────────────────────
    neighbours = nearest_facts(
        story_id, [f["embedding"] for f in sources], n_results=top_k + 1,
        max_chapter_number=chapter_number
    )

    candidates: Dict[str, Dict] = {}
    for fact, similar_facts in zip(sources, neighbours):
        for similar in similar_facts:
            if similar["id"] == fact["id"] or similar["similarity"] < similarity_threshold:
                continue
            # ── Stage 2: rule-based pre-filter ────────────────────────────
            if not rule_based_prefilter(fact, similar):
                continue
            if chapter_number is not None and chapter_number not in (
                    fact["chapter_number"], similar["chapter_number"]):
                continue
            key = pair_key(fact, similar)
            if key in candidates and candidates[key]["similarity"] >= similar["similarity"]:
                continue
            # order the pair by chapter so "A" is the earlier one
            a, b = sorted((fact, similar), key=lambda f: (f["chapter_number"] or 0, f["sentence"]))
            candidates[key] = {
                "pair_key":         key,
                "fact_a":           a["fact"],
                "fact_b":           b["fact"],
                "sentence_a":       a["sentence"],
                "sentence_b":       b["sentence"],
                "chapter_a_id":     a["chapter_id"],
                "chapter_b_id":     b["chapter_id"],
                "chapter_a_number": a["chapter_number"],
                "chapter_b_number": b["chapter_number"],
                "shared":           ", ".join(shared_entities(fact, similar)),
                "similarity":       similar["similarity"],
                "signal":           has_signal(a["sentence"], b["sentence"]),
            }

    return sorted(candidates.values(), key=lambda p: (p["signal"], p["similarity"]), reverse=True)


async def _check_one(pair: Dict, limit: asyncio.Semaphore) -> Dict:
    loop = asyncio.get_running_loop()
    try:
        async with limit:
            result = await loop.run_in_executor(
                None, check_contradiction_sync, pair["sentence_a"], pair["sentence_b"], pair["shared"]
            )
        return {"pair": pair, "result": result, "error": None}
    except LLMError as e:
        return {"pair": pair, "result": None, "error": str(e)}


def check_pairs(pairs: List[Dict]) -> List[Dict]:
    """
    Stage 3: LLM checks in parallel, at most MAX_CONCURRENT_CALLS at once so a
    burst doesn't blow through the rate limit. Returns one
    {"pair", "result" (or None), "error" (or None)} per pair, in order.
    """
    async def run():
        limit = asyncio.Semaphore(MAX_CONCURRENT_CALLS)
        return await asyncio.gather(*(_check_one(p, limit) for p in pairs))
    return asyncio.run(run()) if pairs else []
