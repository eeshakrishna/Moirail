from typing import Dict, Optional

from services.llm import LLMError, chat_json

RECOMMENDATION_PROMPT = """You are a story consistency coach helping a writer resolve a plot contradiction.

These two sentences from the writer's story contradict each other:
Sentence A: {sentence_a}
Sentence B: {sentence_b}
Why they contradict: {reason}
{style_context}

Give the writer two things:
1. A concrete fix suggestion — which sentence to rewrite and how, or how to reconcile both. Refer to the story text, not to "Fact A" or "Sentence B"
2. A plot direction — a way to write forward from here that resolves the contradiction naturally in the story

{style_instruction}

Respond with ONLY valid JSON, no markdown, no explanation:
{{"fix_suggestion": "1-2 sentences", "plot_direction": "1-2 sentences"}}"""


def _build_style_context(style_profile: Optional[Dict]) -> tuple:
    """Builds the style-context block and instruction line for the prompt."""
    if not style_profile:
        return "", ""

    style_context = (
        f"The author's writing style profile: tone={style_profile.get('tone', 'unspecified')}, "
        f"pacing={style_profile.get('pacing', 'unspecified')}, "
        f"vocabulary={style_profile.get('vocabulary', 'unspecified')}. "
        f"Summary: {style_profile.get('summary', '')}"
    )
    style_instruction = "Write both suggestions to match this author's voice and tone."
    return style_context, style_instruction


def generate_recommendation(
    sentence_a: str,
    sentence_b: str,
    reason: str,
    style_profile: Optional[Dict] = None
) -> Dict:
    """
    Generates a fix suggestion + plot direction for a single contradiction.
    If a style_profile dict is provided, suggestions are written to match
    the author's inferred voice (Session 7 Story Coach behavior).
    Never raises, so one failed recommendation doesn't break the whole
    contradictions response. On failure both suggestions are None and
    "error" says why, so the UI can show a "couldn't generate" state instead
    of displaying an error message as if it were a suggestion.
    """
    style_context, style_instruction = _build_style_context(style_profile)

    prompt = RECOMMENDATION_PROMPT.format(
        sentence_a=sentence_a,
        sentence_b=sentence_b,
        reason=reason,
        style_context=style_context,
        style_instruction=style_instruction
    )

    try:
        result = chat_json(prompt, max_tokens=250, temperature=0.4)
    except LLMError as e:
        return {"fix_suggestion": None, "plot_direction": None, "error": str(e)}

    return {
        "fix_suggestion": str(result.get("fix_suggestion", "")) or None,
        "plot_direction": str(result.get("plot_direction", "")) or None,
        "error": None
    }