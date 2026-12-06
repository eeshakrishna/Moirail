import asyncio
from typing import Dict, List

from services.llm import LLMError, chat_json
from services.vector_store import search_story_facts

CONTRADICTION_PROMPT = """You are a narrative consistency checker.

Given two facts from the same story, determine if they contradict each other.

Fact A: {fact_a}
Fact B: {fact_b}

Rules:
- A contradiction requires the SAME entity to have conflicting states
- "Jon Snow never left the Wall" vs "Jon Snow visited King's Landing" = contradiction
- "Arya fears water" vs "Arya swam across a bay" = contradiction
- Facts about DIFFERENT entities cannot contradict each other
- Facts that could both be true simultaneously are NOT contradictions

Respond with ONLY valid JSON, no markdown, no explanation:
{{"is_contradiction": true or false, "confidence": 0.0 to 1.0, "reason": "one sentence", "severity": "low" or "medium" or "high"}}"""

# If neither fact contains one of these, the pair is very unlikely to be a
# contradiction, so we skip the LLM call.
CONTRADICTION_SIGNALS = [
    "never", "always", "cannot", "can't", "impossible",
    "terrified", "afraid", "fear", "only", "first", "last",
    "dead", "alive", "killed", "born", "left", "stayed",
    "visited", "swam", "flew", "commanded", "led", "ruled"
]


def _entities(fact: Dict) -> set:
    """The entities a fact is about, from the metadata stored alongside it in ChromaDB."""
    return {
        e.strip().lower()
        for e in (fact.get("source_entity", ""), fact.get("target_entity", ""))
        if e and e.strip()
    }


def same_entity_check(fact_a: Dict, fact_b: Dict) -> bool:
    """Do these two facts share at least one entity? If not, they can't contradict."""
    return bool(_entities(fact_a) & _entities(fact_b))


def rule_based_prefilter(fact_a: Dict, fact_b: Dict) -> bool:
    """
    Fast check before calling the LLM. Returns True if the pair is worth
    checking. Removes obviously unrelated pairs without any API call.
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

    if not same_entity_check(fact_a, fact_b):
        return False

    return any(w in text_a or w in text_b for w in CONTRADICTION_SIGNALS)


def check_contradiction_sync(fact_a: str, fact_b: str) -> Dict:
    """Single LLM contradiction check. Raises LLMError if the call fails."""
    result = chat_json(
        CONTRADICTION_PROMPT.format(fact_a=fact_a, fact_b=fact_b),
        max_tokens=150,
        temperature=0.1
    )
    return {
        "is_contradiction": bool(result.get("is_contradiction", False)),
        "confidence":       float(result.get("confidence", 0.0)),
        "reason":           str(result.get("reason", "")),
        "severity":         str(result.get("severity", "low"))
    }


async def check_pair_async(pair: Dict) -> Dict:
    """
    Runs one LLM check in a worker thread so checks happen in parallel.
    Returns {"contradiction": dict or None, "error": str or None}.
    """
    loop = asyncio.get_running_loop()
    try:
        result = await loop.run_in_executor(
            None, check_contradiction_sync, pair["fact_a"], pair["fact_b"]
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
    top_k: int = 3,
    max_pairs: int = 20
) -> Dict:
    """
    Three-stage pipeline:
    1. Vector similarity filter  — only check similar facts
    2. Rule-based pre-filter     — skip obviously unrelated pairs
    3. Parallel LLM checks       — only on pairs that passed both filters

    Returns {"contradictions": [...], "pairs_checked": int, "errors": [str]}.
    """
    pairs_to_check = []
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

            pair_key = frozenset((new_fact_text, similar["fact"]))
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)

            # ── Stage 2: Rule-based pre-filter ────────────────────────────
            if not rule_based_prefilter(new_fact, similar):
                continue

            pairs_to_check.append({
                "fact_a":               new_fact_text,
                "fact_b":               similar["fact"],
                "similarity":           similar["similarity"],
                "sentence_a":           new_fact.get("sentence", ""),
                "sentence_b":           similar.get("sentence", ""),
                "confidence_threshold": confidence_threshold
            })

            if len(pairs_to_check) >= max_pairs:
                break
        if len(pairs_to_check) >= max_pairs:
            break

    if not pairs_to_check:
        return {"contradictions": [], "pairs_checked": 0, "errors": []}

    # ── Stage 3: Parallel LLM checks ──────────────────────────────────────
    results = await asyncio.gather(*(check_pair_async(p) for p in pairs_to_check))

    return {
        "contradictions": deduplicate([r["contradiction"] for r in results if r["contradiction"]]),
        "pairs_checked":  len(pairs_to_check),
        "errors":         [r["error"] for r in results if r["error"]]
    }


def find_contradictions(
    story_id: int,
    new_facts: List[Dict],
    similarity_threshold: float = 0.35,
    confidence_threshold: float = 0.85,
    top_k: int = 3,
    max_pairs: int = 20
) -> Dict:
    """Sync wrapper for non-async callers. See find_contradictions_async."""
    return asyncio.run(find_contradictions_async(
        story_id, new_facts, similarity_threshold, confidence_threshold, top_k, max_pairs
    ))
