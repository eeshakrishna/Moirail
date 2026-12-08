from typing import Dict, Optional

from services.llm import LLMError, chat_json

RECOMMENDATION_PROMPT = """You are a story consistency coach helping a writer resolve a plot contradiction.

These two sentences from the writer's story contradict each other:
Sentence A ({where_a}): {sentence_a}
Sentence B ({where_b}): {sentence_b}
Why they contradict: {reason}

The story around sentence A:
\"\"\"{context_a}\"\"\"

The story around sentence B:
\"\"\"{context_b}\"\"\"
{style_context}

Give the writer two things:
1. A concrete fix suggestion — which sentence to rewrite and how, or how to reconcile both, so it fits the surrounding story. Refer to the story text, not to "Fact A" or "Sentence B"
2. A plot direction — a way to write forward from here that resolves the contradiction naturally in the story

{style_instruction}

Respond with ONLY valid JSON, no markdown, no explanation:
{{"fix_suggestion": "1-2 sentences", "plot_direction": "1-2 sentences"}}"""


def _build_style_context(style_profile: Optional[Dict]) -> tuple:
    """Builds the style-context block and instruction line for the prompt."""
    if not style_profile:
        return "", ""

    themes = ", ".join(style_profile.get("recurring_themes") or []) or "unspecified"
    style_context = (
        "\nThe author's writing style profile: "
        f"tone={style_profile.get('tone', 'unspecified')}, "
        f"pacing={style_profile.get('pacing', 'unspecified')}, "
        f"vocabulary={style_profile.get('vocabulary', 'unspecified')}, "
        f"sentences={style_profile.get('sentence_style', 'unspecified')}, "
        f"dialogue={style_profile.get('dialogue_style', 'unspecified')}, "
        f"themes={themes}. "
        f"Summary: {style_profile.get('summary', '')}"
    )
    style_instruction = "Write both suggestions to match this author's voice and tone."
    return style_context, style_instruction


def generate_recommendation(
    sentence_a: str,
    sentence_b: str,
    reason: str,
    style_profile: Optional[Dict] = None,
    chapter_a: Optional[int] = None,
    chapter_b: Optional[int] = None,
    context_a: str = "",
    context_b: str = "",
) -> Dict:
    """
    Generates a fix suggestion + plot direction for a single contradiction.
    Uses the story text around each sentence (context_a/b) so the fix fits
    the scene, and the author's style profile if they have one.
    Never raises, so one failed recommendation doesn't break a scan. On
    failure both suggestions are None and "error" says why, so the UI can show
    a "couldn't generate" state instead of an error message posing as a
    suggestion.
    """
    style_context, style_instruction = _build_style_context(style_profile)

    prompt = RECOMMENDATION_PROMPT.format(
        sentence_a=sentence_a,
        sentence_b=sentence_b,
        where_a=f"chapter {chapter_a}" if chapter_a is not None else "earlier",
        where_b=f"chapter {chapter_b}" if chapter_b is not None else "later",
        reason=reason,
        context_a=context_a or sentence_a,
        context_b=context_b or sentence_b,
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
