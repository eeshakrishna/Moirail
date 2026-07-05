from groq import Groq
import json
import os
from typing import Dict, Optional
from dotenv import load_dotenv

load_dotenv()

client = Groq(api_key=os.getenv("GROQ_API_KEY"))

RECOMMENDATION_PROMPT = """You are a story consistency coach helping a writer resolve a plot contradiction.

Fact A: {fact_a}
Fact B: {fact_b}
Why these contradict: {reason}
{style_context}

Give the writer two things:
1. A concrete fix suggestion — which fact should change, or how to reconcile both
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
    fact_a: str,
    fact_b: str,
    reason: str,
    style_profile: Optional[Dict] = None
) -> Dict:
    """
    Generates a fix suggestion + plot direction for a single contradiction.
    If a style_profile dict is provided, suggestions are written to match
    the author's inferred voice (Session 7 Story Coach behavior).
    Falls back to generic suggestions on parse failure — never raises,
    so a bad LLM response never breaks the contradictions endpoint.
    """
    style_context, style_instruction = _build_style_context(style_profile)

    prompt = RECOMMENDATION_PROMPT.format(
        fact_a=fact_a,
        fact_b=fact_b,
        reason=reason,
        style_context=style_context,
        style_instruction=style_instruction
    )

    try:
        response = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[{"role": "user", "content": prompt}],
            max_tokens=200,
            temperature=0.4
        )

        raw = response.choices[0].message.content.strip()

        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        raw = raw.strip()

        result = json.loads(raw)

        return {
            "fix_suggestion": str(result.get("fix_suggestion", "")),
            "plot_direction": str(result.get("plot_direction", ""))
        }

    except (json.JSONDecodeError, Exception) as e:
        return {
            "fix_suggestion": f"Could not generate suggestion: {str(e)}",
            "plot_direction": ""
        }