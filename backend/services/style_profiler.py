from typing import Dict

from services.llm import chat_json

# ── The three writing prompts shown on first login ─────────────────────────
# Frontend (Session 6+) fetches these and renders them as a 3-step flow.
WRITING_PROMPTS = {
    "continuation": {
        "id": "continuation",
        "title": "Continue the scene",
        "prompt": (
            "A character opens a door they were told never to open. "
            "Write what happens next, in your own style (3-5 sentences)."
        )
    },
    "climax_resolution": {
        "id": "climax_resolution",
        "title": "Resolve the climax",
        "prompt": (
            "Two allies discover one of them has been lying since the start. "
            "Write how this confrontation resolves (3-5 sentences)."
        )
    },
    "character_voice": {
        "id": "character_voice",
        "title": "Give a character their voice",
        "prompt": (
            "Write a short piece of dialogue (4-6 lines) for a character "
            "who is trying to stay calm while secretly panicking."
        )
    }
}

STYLE_ANALYSIS_PROMPT = """You are a literary style analyst.

Below are three short writing samples from the same author, written in response to different prompts.
Analyze their writing style across these responses and produce a structured profile.

Sample 1 (continuation): {continuation}

Sample 2 (climax resolution): {climax}

Sample 3 (character voice/dialogue): {character_voice}

Respond with ONLY valid JSON, no markdown, no explanation:
{{
  "tone": "1-2 words, e.g. dark, whimsical, terse",
  "pacing": "1-2 words, e.g. fast, deliberate, meandering",
  "vocabulary": "1-2 words, e.g. sparse, ornate, plain",
  "sentence_style": "short phrase describing sentence structure habits",
  "dialogue_style": "short phrase describing how they write dialogue/voice",
  "recurring_themes": ["1-3 short theme words inferred from the samples"],
  "summary": "one sentence overall description of the author's voice"
}}"""


def get_prompts() -> Dict:
    """Returns the 3 prompts for the frontend to render."""
    return WRITING_PROMPTS


def analyze_style(continuation: str, climax: str, character_voice: str) -> Dict:
    """
    Sends the three writing samples to the LLM and returns a structured
    style profile dict.

    Raises services.llm.LLMError if the call fails. The router turns that
    into an HTTP error, so a placeholder "unspecified" profile is never saved
    and then used to steer recommendations.
    """
    profile = chat_json(
        STYLE_ANALYSIS_PROMPT.format(
            continuation=continuation,
            climax=climax,
            character_voice=character_voice
        ),
        max_tokens=400,
        temperature=0.3
    )

    # normalize shape defensively
    return {
        "tone": str(profile.get("tone", "unspecified")),
        "pacing": str(profile.get("pacing", "unspecified")),
        "vocabulary": str(profile.get("vocabulary", "unspecified")),
        "sentence_style": str(profile.get("sentence_style", "unspecified")),
        "dialogue_style": str(profile.get("dialogue_style", "unspecified")),
        "recurring_themes": list(profile.get("recurring_themes", [])),
        "summary": str(profile.get("summary", ""))
    }
