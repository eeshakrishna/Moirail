import asyncio
import os
from typing import Dict, List

from services.llm import MAX_CONCURRENT_CALLS, LLMError, chat_json
from services.vector_store import search_story_facts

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

Respond with ONLY valid JSON, no markdown, no explanation:
{{"is_contradiction": true or false, "confidence": 0.0 to 1.0, "reason": "one sentence", "severity": "low" or "medium" or "high"}}"""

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
        max_tokens=150,
        temperature=0.1,
        model=CLASSIFIER_MODEL
    )
    return {
        "is_contradiction": bool(result.get("is_contradiction", False)),
        "confidence":       float(result.get("confidence", 0.0)),
        "reason":           str(result.get("reason", "")),
        "severity":         str(result.get("severity", "low"))
    }


async def check_pair_async(pair: Dict, limit: asyncio.Semaphore) -> Dict:
    """
    Runs one LLM check in a worker thread so checks happen in parallel.
    Returns {"contradiction": dict or None, "error": str or None}.
    """
    loop = asyncio.get_running_loop()
    try:
        async with limit:
            result = await loop.run_in_executor(
                None, check_contradiction_sync, pair["sentence_a"], pair["sentence_b"], pair["shared"]
            )
    except LLMError as e:
        return {"contradiction": None, "error": str(e)}

    if result["is_contradiction"] and result["confidence"] >= pair["confidence_threshold"]:
        return {
            "contradiction": {
                "fact_a":     pair["fact_a"],
                "fact_b":     pair["fact_b"],
                "confidence": result["confidence"],
                "reason":     result["reason"],
                "severity":   result["severity"],
                "similarity": pair["similarity"],
                "sentence_a": pair["sentence_a"],
                "sentence_b": pair["sentence_b"]
            },
            "error": None
        }
    return {"contradiction": None, "error": None}


def deduplicate(contradictions: List[Dict]) -> List[Dict]:
    """
    One contradiction per pair of source sentences, keeping the highest
    confidence. A single sentence often produces several facts. For example,
    "Jon Snow has never left the Wall and knows nothing of the South" gives
    Jon/Wall and Jon/South. Without this, one real contradiction would show
    up once for every fact taken from those sentences.
    """
    best: Dict[frozenset, Dict] = {}
    for c in contradictions:
        key = frozenset((c["sentence_a"], c["sentence_b"]))
        if key not in best or c["confidence"] > best[key]["confidence"]:
            best[key] = c
    return sorted(best.values(), key=lambda x: x["confidence"], reverse=True)


async def find_contradictions_async(
    story_id: int,
    new_facts: List[Dict],
    similarity_threshold: float = 0.35,
    confidence_threshold: float = 0.85,
    top_k: int = 4,
    max_pairs: int = 20
) -> Dict:
    """
    Three-stage pipeline:
    1. Vector similarity filter  — only check similar facts
    2. Rule-based pre-filter     — skip obviously unrelated pairs
    3. Parallel LLM checks       — only on pairs that passed both filters

    Returns {"contradictions": [...], "pairs_checked": int,
             "pairs_skipped": int (candidates over the max_pairs cap), "errors": [str]}.
    """
    candidates = []
    seen_pairs = set()

    # ── Stage 1: Vector similarity filter ─────────────────────────────────
    for new_fact in new_facts:
        new_fact_text = new_fact.get("fact", "")
        if not new_fact_text:
            continue

        for similar in search_story_facts(story_id, new_fact_text, n_results=top_k + 1):
            if similar["fact"] == new_fact_text:
                continue
            if similar["similarity"] < similarity_threshold:
                continue

            # one LLM call per sentence pair: several facts can come from the
            # same sentence, and the LLM only ever sees the sentences
            pair_key = frozenset((new_fact.get("sentence", new_fact_text),
                                  similar.get("sentence", similar["fact"])))
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)

            # ── Stage 2: Rule-based pre-filter ────────────────────────────
            if not rule_based_prefilter(new_fact, similar):
                continue

            candidates.append({
                "fact_a":               new_fact_text,
                "fact_b":               similar["fact"],
                "similarity":           similar["similarity"],
                "sentence_a":           new_fact.get("sentence", ""),
                "sentence_b":           similar.get("sentence", ""),
                "shared":               ", ".join(shared_entities(new_fact, similar)),
                "confidence_threshold": confidence_threshold,
                "signal":               has_signal(new_fact.get("sentence", ""),
                                                   similar.get("sentence", ""))
            })

    if not candidates:
        return {"contradictions": [], "pairs_checked": 0, "pairs_skipped": 0, "errors": []}

    # hard cap on LLM calls per request: most promising pairs first
    candidates.sort(key=lambda p: (p["signal"], p["similarity"]), reverse=True)
    pairs_to_check = candidates[:max_pairs]
    pairs_skipped = len(candidates) - len(pairs_to_check)

    # ── Stage 3: Parallel LLM checks ──────────────────────────────────────
    # parallel, but capped so a burst doesn't blow through the rate limit
    limit = asyncio.Semaphore(MAX_CONCURRENT_CALLS)
    results = await asyncio.gather(*(check_pair_async(p, limit) for p in pairs_to_check))

    return {
        "contradictions": deduplicate([r["contradiction"] for r in results if r["contradiction"]]),
        "pairs_checked":  len(pairs_to_check),
        "pairs_skipped":  pairs_skipped,
        "errors":         [r["error"] for r in results if r["error"]]
    }


def find_contradictions(
    story_id: int,
    new_facts: List[Dict],
    similarity_threshold: float = 0.35,
    confidence_threshold: float = 0.85,
    top_k: int = 4,
    max_pairs: int = 20
) -> Dict:
    """Sync wrapper for non-async callers. See find_contradictions_async."""
    return asyncio.run(find_contradictions_async(
        story_id, new_facts, similarity_threshold, confidence_threshold, top_k, max_pairs
    ))
