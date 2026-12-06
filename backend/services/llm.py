"""
Shared Groq client for every LLM call in the backend.

One place to change the model, and one place that turns "the model said
something unusable" into an exception. Callers decide what to do with a
failure, but they can no longer mistake one for a real answer (e.g. a failed
contradiction check silently reading as "no contradiction").
"""
import json
import logging
import os
from typing import Optional

from dotenv import load_dotenv
from groq import Groq

load_dotenv()

logger = logging.getLogger("moirail.llm")

# llama-3.1-8b-instant was retired by Groq in June 2026. gpt-oss-20b is the
# fast, cheap option that still gives reliable JSON. Override with GROQ_MODEL
# (e.g. openai/gpt-oss-120b for harder calls) without touching code.
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")

# The free tier allows ~8k tokens/minute, so bursts of parallel checks get
# 429s. The SDK retries those with backoff and honours the server's
# retry-after header, so more retries just means waiting instead of failing.
_client = Groq(api_key=os.getenv("GROQ_API_KEY"), max_retries=6)

# Most LLM calls allowed in flight at once (see contradiction stage 3).
MAX_CONCURRENT_CALLS = int(os.getenv("LLM_MAX_CONCURRENCY", "4"))


class LLMError(Exception):
    """The LLM call failed or returned something we couldn't parse."""


def _is_reasoning_model(model: str) -> bool:
    return model.startswith("openai/gpt-oss") or model.startswith("qwen/")


def _extract_json_object(raw: str) -> dict:
    """Parses the first {...} block in raw, tolerating code fences or stray prose."""
    start = raw.find("{")
    end = raw.rfind("}")
    if start == -1 or end <= start:
        raise LLMError(f"No JSON object in response: {raw[:200]!r}")
    try:
        return json.loads(raw[start:end + 1])
    except json.JSONDecodeError as e:
        raise LLMError(f"Invalid JSON ({e}): {raw[:200]!r}") from e


def chat_json(
    prompt: str,
    max_tokens: int = 300,
    temperature: float = 0.2,
    model: Optional[str] = None
) -> dict:
    """
    Sends a single-turn prompt and returns the parsed JSON object.
    Raises LLMError on any failure: network, empty output, unparseable output.

    max_tokens is the budget for the visible answer. Reasoning models spend
    extra tokens thinking before they answer, so we add headroom for them,
    otherwise they can use the whole budget thinking and return nothing.
    """
    model = model or MODEL
    kwargs = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperature,
    }
    if _is_reasoning_model(model):
        kwargs["reasoning_effort"] = "low"
        kwargs["max_completion_tokens"] = max_tokens + 1500
    else:
        kwargs["max_completion_tokens"] = max_tokens

    try:
        response = _client.chat.completions.create(**kwargs)
    except Exception as e:
        logger.warning("Groq request failed: %s: %s", type(e).__name__, e)
        raise LLMError(f"{type(e).__name__}: {e}") from e

    choice = response.choices[0]
    raw = (choice.message.content or "").strip()
    if not raw:
        raise LLMError(f"Empty response (finish_reason={choice.finish_reason})")

    try:
        return _extract_json_object(raw)
    except LLMError as e:
        logger.warning("Unparseable LLM output: %s", e)
        raise
