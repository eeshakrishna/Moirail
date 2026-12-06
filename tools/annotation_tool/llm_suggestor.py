"""
Sends a snippet to Groq, gets back suggested (text, label) pairs, and
computes character offsets by searching for the exact substring in the
snippet. The LLM never computes offsets itself — offsets are only ever
derived from an actual string match in the source text.
"""
from groq import Groq
import json
import os
import re
from dotenv import load_dotenv
from config import SUGGESTION_PROMPT, LABEL_DEFINITIONS, LABELS

load_dotenv()
client = Groq(api_key=os.getenv("GROQ_API_KEY"))

# llama-3.1-8b-instant was deprecated by Groq (June 17, 2026). Using the
# bigger gpt-oss-120b here by default — stronger structured-output
# reliability, which matters more for this tool than raw speed.
# Override via GROQ_MODEL env var without touching code, e.g. to fall back
# to a smaller/faster model if you want quicker iteration while testing.
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")


def find_all_occurrences(text: str, substring: str) -> list:
    """
    Returns all (start, end) character spans where substring appears
    in text (case-sensitive exact match). Used to disambiguate when
    a suggested entity text appears more than once in a snippet.
    """
    if not substring:
        return []
    spans = []
    start = 0
    while True:
        idx = text.find(substring, start)
        if idx == -1:
            break
        spans.append((idx, idx + len(substring)))
        start = idx + 1
    return spans


def drop_overlapping(labels: list) -> list:
    """
    spaCy NER can't train on overlapping spans. Keeps the longest span where
    spans overlap (ties: the earlier one) and returns them sorted by position.
    labels: list of {"start", "end", "label"}.
    """
    kept = []
    for lab in sorted(labels, key=lambda l: (-(l["end"] - l["start"]), l["start"])):
        if all(lab["end"] <= k["start"] or lab["start"] >= k["end"] for k in kept):
            kept.append(lab)
    return sorted(kept, key=lambda l: l["start"])


def extract_json_objects(text: str):
    """
    Scans raw text for balanced {...} blocks and parses each as JSON,
    independent of whether the model wrapped them in a [...] array,
    separated them with commas on one line, or put one per line.
    This matters because models don't reliably follow "one per line"
    instructions and often fall back to a standard JSON array instead.

    A truncated trailing object (cut off mid-generation, brace never
    closes) is silently dropped rather than breaking everything before it.

    Returns (parsed_objects, num_candidates_found) — num_candidates lets
    the caller distinguish "found blocks but they were malformed" from
    "found nothing at all", which matters for diagnosing failures.
    """
    results = []
    num_candidates = 0
    i = 0
    n = len(text)

    while i < n:
        if text[i] != "{":
            i += 1
            continue

        depth = 0
        in_string = False
        escape = False
        j = i
        closed = False

        while j < n:
            c = text[j]
            if in_string:
                if escape:
                    escape = False
                elif c == "\\":
                    escape = True
                elif c == '"':
                    in_string = False
            else:
                if c == '"':
                    in_string = True
                elif c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
                    if depth == 0:
                        candidate = text[i:j + 1]
                        num_candidates += 1
                        try:
                            results.append(json.loads(candidate))
                        except json.JSONDecodeError:
                            pass
                        closed = True
                        break
            j += 1

        if not closed:
            # unbalanced to end of text — truncated mid-object, nothing
            # more to find after this point
            break

        i = j + 1

    return results, num_candidates


def _strip_code_fences(raw: str) -> str:
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    return raw.strip()


def suggest_entities(snippet_text: str) -> list:
    """
    Returns a list of dicts: {"text": ..., "label": ..., "occurrences": [(start,end), ...]}
    "occurrences" is empty if the LLM hallucinated text that doesn't actually
    appear in the snippet — those suggestions should be discarded or flagged,
    never auto-accepted.

    Parses the response as NDJSON (one object per line) rather than a single
    JSON array — this means one malformed or truncated line only drops that
    one suggestion instead of invalidating the entire response, which is
    what was happening with array-based parsing on longer/denser snippets.
    """
    prompt = SUGGESTION_PROMPT.format(
        label_definitions=LABEL_DEFINITIONS,
        text=snippet_text
    )

    raw = None
    try:
        create_kwargs = {
            "model": MODEL,
            "messages": [{"role": "user", "content": prompt}],
            # gpt-oss/qwen reasoning models spend part of the budget on
            # internal chain-of-thought before writing output. Too low a
            # ceiling means the model can burn it all on reasoning and
            # return a genuinely empty response (JSONDecodeError char 0).
            "max_completion_tokens": 4000,
            "temperature": 0.1
        }
        # only reasoning-capable models support this param — passing it to
        # a non-reasoning model would raise a 400, so gate it explicitly
        if MODEL.startswith("openai/gpt-oss") or MODEL.startswith("qwen/"):
            create_kwargs["reasoning_effort"] = "low"  # this is extraction, not deep reasoning

        response = client.chat.completions.create(**create_kwargs)
        raw = _strip_code_fences(response.choices[0].message.content.strip())

        if not raw:
            finish_reason = getattr(response.choices[0], "finish_reason", "unknown")
            return [{
                "text": "", "label": "", "occurrences": [],
                "is_error": True,
                "error": (
                    f"Model returned empty content (finish_reason={finish_reason}). "
                    f"Likely ran out of tokens on internal reasoning before writing output — "
                    f"try raising max_completion_tokens further or check GROQ_MODEL."
                ),
                "raw_preview": "(empty)"
            }]

    except Exception as e:
        return [{
            "text": "", "label": "", "occurrences": [],
            "is_error": True,
            "error": f"{type(e).__name__}: {e}",
            "raw_preview": "(request failed before a response was received)"
        }]

    objects, num_candidates = extract_json_objects(raw)

    results = []
    for obj in objects:
        text = str(obj.get("text", "")).strip()
        label = str(obj.get("label", "")).strip().upper()

        if label not in LABELS or not text:
            continue  # skip malformed/hallucinated label names

        occurrences = find_all_occurrences(snippet_text, text)
        results.append({
            "text": text,
            "label": label,
            "occurrences": occurrences,  # empty list = hallucinated, doesn't actually appear
            "is_error": False
        })

    # If we found zero valid {...} blocks at all in a non-empty response,
    # something is genuinely wrong (not just "no entities in this snippet").
    if not results and num_candidates == 0 and raw:
        preview = raw[:300] + ("..." if len(raw) > 300 else "")
        return [{
            "text": "", "label": "", "occurrences": [],
            "is_error": True,
            "error": "No JSON objects found anywhere in the response",
            "raw_preview": preview
        }]

    return results