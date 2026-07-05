from groq import Groq
import json
import os
from typing import Dict
from dotenv import load_dotenv

load_dotenv()

client = Groq(api_key=os.getenv("GROQ_API_KEY"))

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
    Sends the three writing samples to Groq and returns a structured
    style profile dict. Falls back to a generic profile on parse failure
    rather than raising, so a bad LLM response never blocks story upload flow.
    """
    prompt = STYLE_ANALYSIS_PROMPT.format(
        continuation=continuation,
        climax=climax,
        character_voice=character_voice
    )

    try:
        response = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[{"role": "user", "content": prompt}],
            max_tokens=300,
            temperature=0.3
        )

        raw = response.choices[0].message.content.strip()

        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        raw = raw.strip()

        profile = json.loads(raw)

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

    except (json.JSONDecodeError, Exception) as e:
        return {
            "tone": "unspecified",
            "pacing": "unspecified",
            "vocabulary": "unspecified",
            "sentence_style": "unspecified",
            "dialogue_style": "unspecified",
            "recurring_themes": [],
            "summary": f"Style analysis failed: {str(e)}"
        }