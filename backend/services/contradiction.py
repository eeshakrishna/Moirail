from groq import Groq
import json
import os
import asyncio
from typing import List, Dict, Optional
from dotenv import load_dotenv
from services.vector_store import search_story_facts

load_dotenv()

client = Groq(api_key=os.getenv("GROQ_API_KEY"))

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


def extract_primary_entity(fact_text: str) -> str:
    """
    Extract the primary entity from a fact string.
    Fact format: "Entity RELATION Target. Context: sentence"
    Returns the subject entity for grouping.
    """
    try:
        return fact_text.split(" ")[0] + " " + fact_text.split(" ")[1]
    except IndexError:
        return fact_text.split(" ")[0]


def same_entity_check(fact_a: str, fact_b: str) -> bool:
    """
    Quick check — do these two facts share a primary entity?
    If not, skip the LLM call entirely.
    """
    entity_a = extract_primary_entity(fact_a).lower()
    entity_b = extract_primary_entity(fact_b).lower()

    # check if either entity appears in the other fact
    return (
        entity_a in fact_b.lower() or
        entity_b in fact_a.lower() or
        entity_a == entity_b
    )


def rule_based_prefilter(fact_a: str, fact_b: str) -> bool:
    """
    Fast rule-based check before calling LLM.
    Returns True if the pair is worth checking, False to skip.

    This eliminates obviously unrelated pairs without any API call.
    """
    fact_a_lower = fact_a.lower()
    fact_b_lower = fact_b.lower()

    # skip if facts are identical
    if fact_a_lower == fact_b_lower:
        return False

    # skip if no shared entity
    if not same_entity_check(fact_a, fact_b):
        return False

    # contradiction signal words — if neither fact has any, skip
    contradiction_signals = [
        "never", "always", "cannot", "can't", "impossible",
        "terrified", "afraid", "fear", "only", "first", "last",
        "dead", "alive", "killed", "born", "left", "stayed",
        "visited", "swam", "flew", "commanded", "led", "ruled"
    ]

    has_signal = any(
        word in fact_a_lower or word in fact_b_lower
        for word in contradiction_signals
    )

    return has_signal


def check_contradiction_sync(fact_a: str, fact_b: str) -> Dict:
    """Single synchronous LLM contradiction check."""
    prompt = CONTRADICTION_PROMPT.format(fact_a=fact_a, fact_b=fact_b)

    try:
        response = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[{"role": "user", "content": prompt}],
            max_tokens=100,
            temperature=0.1
        )

        raw = response.choices[0].message.content.strip()

        # strip markdown fences if model adds them
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        raw = raw.strip()

        result = json.loads(raw)

        return {
            "is_contradiction": bool(result.get("is_contradiction", False)),
            "confidence":       float(result.get("confidence", 0.0)),
            "reason":           str(result.get("reason", "")),
            "severity":         str(result.get("severity", "low"))
        }

    except (json.JSONDecodeError, Exception) as e:
        return {
            "is_contradiction": False,
            "confidence":       0.0,
            "reason":           f"Parse error: {str(e)}",
            "severity":         "low"
        }


async def check_pair_async(
    fact_a: str,
    fact_b: str,
    meta: Dict
) -> Optional[Dict]:
    """Async wrapper for parallel LLM calls."""
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(
        None,
        check_contradiction_sync,
        fact_a,
        fact_b
    )

    if result["is_contradiction"] and \
       result["confidence"] >= meta["confidence_threshold"]:
        return {
            "fact_a":     fact_a,
            "fact_b":     fact_b,
            "confidence": result["confidence"],
            "reason":     result["reason"],
            "severity":   result["severity"],
            "similarity": meta["similarity"],
            "sentence_a": meta["sentence_a"],
            "sentence_b": meta["sentence_b"]
        }
    return None


async def find_contradictions_async(
    story_id: int,
    new_facts: List[Dict],
    similarity_threshold: float = 0.35,
    confidence_threshold: float = 0.85,
    top_k: int = 3,
    max_pairs: int = 20
) -> List[Dict]:
    """
    Three-stage pipeline:
    1. Vector similarity filter  — only check similar facts
    2. Rule-based pre-filter     — skip obviously unrelated pairs
    3. Parallel LLM checks       — only on pairs that passed both filters
    """
    pairs_to_check = []
    checked_pairs  = set()

    # ── Stage 1: Vector similarity filter ─────────────────────────────────
    for new_fact in new_facts:
        new_fact_text = new_fact.get("fact", "")
        if not new_fact_text:
            continue

        similar_facts = search_story_facts(
            story_id,
            new_fact_text,
            n_results=top_k + 1
        )

        for similar in similar_facts:
            if similar["fact"] == new_fact_text:
                continue
            if similar["similarity"] < similarity_threshold:
                continue

            pair_key = tuple(sorted([new_fact_text, similar["fact"]]))
            if pair_key in checked_pairs:
                continue
            checked_pairs.add(pair_key)

            # ── Stage 2: Rule-based pre-filter ────────────────────────────
            if not rule_based_prefilter(new_fact_text, similar["fact"]):
                continue  # skip — save the LLM call

            pairs_to_check.append({
                "fact_a":               new_fact_text,
                "fact_b":               similar["fact"],
                "similarity":           similar["similarity"],
                "sentence_a":           new_fact.get("sentence", ""),
                "sentence_b":           similar.get("sentence", ""),
                "confidence_threshold": confidence_threshold
            })

            # hard cap on LLM calls per request
            if len(pairs_to_check) >= max_pairs:
                break

        if len(pairs_to_check) >= max_pairs:
            break

    if not pairs_to_check:
        return []

    # ── Stage 3: Parallel LLM checks ──────────────────────────────────────
    tasks = [
        check_pair_async(p["fact_a"], p["fact_b"], p)
        for p in pairs_to_check
    ]

    results  = await asyncio.gather(*tasks)
    contradictions = [r for r in results if r is not None]

    return sorted(contradictions, key=lambda x: x["confidence"], reverse=True)


def find_contradictions(
    story_id: int,
    new_facts: List[Dict],
    similarity_threshold: float = 0.35,
    confidence_threshold: float = 0.85,
    top_k: int = 3,
    max_pairs: int = 20
) -> List[Dict]:
    """Sync wrapper for non-async callers."""
    return asyncio.run(find_contradictions_async(
        story_id,
        new_facts,
        similarity_threshold,
        confidence_threshold,
        top_k,
        max_pairs
    ))