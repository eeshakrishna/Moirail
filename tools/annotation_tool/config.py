"""
Shared config for the annotation tool: label definitions, prompt template, paths.
"""
import os

# ── Paths ────────────────────────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BOOKS_DIR = os.path.join(BASE_DIR, "books")                # drop your .txt source files here
SNIPPETS_CACHE_DIR = os.path.join(BASE_DIR, "snippets_cache")  # split snippets get cached here
ANNOTATIONS_DIR = os.path.join(BASE_DIR, "annotations")    # verified annotations saved here
PROGRESS_FILE = os.path.join(BASE_DIR, "progress.json")   # tracks where you left off
EXPORT_FILE = os.path.join(BASE_DIR, "dataset_export.json")  # final spaCy-ready dataset

# ── Snippet sizing ───────────────────────────────────────────────────────
MIN_SNIPPET_WORDS = 200
MAX_SNIPPET_WORDS = 400

# ── Labels ───────────────────────────────────────────────────────────────
LABELS = [
    "PERSON",
    "GPE",
    "CREATURE",
    "FACTION",
    "TITLE",
    "ARTIFACT",
    "WORLD_RULE",
]

LABEL_DEFINITIONS = """
PERSON: Named human or named mythological character. e.g. Arthur, Odin, Jon Snow

GPE: Countries, kingdoms, cities, realms, islands, or geopolitical locations (real or fictional). e.g. Britain, Camelot, Gondor

CREATURE: Named or plot-important non-human beings. e.g. dragon, troll, hydra, wraith, kraken. Do NOT tag ordinary background animals.

FACTION: Named organizations, houses, political kingdoms, guilds, armies, tribes, orders, cults. e.g. House Stark, Night's Watch, The Empire

TITLE: Formal titles only, WITHOUT the person's name. e.g. "King" not "King Arthur". Lord Commander, Archbishop, High Priest

ARTIFACT: Named or uniquely identifiable legendary objects. e.g. Excalibur, Mjolnir, the One Ring. Do NOT tag generic objects (a sword, a cloak) unless uniquely identified.

WORLD_RULE: Only explicit statements describing how the world/magic/society works. e.g. "Whoever draws the sword shall be king." Do NOT tag ordinary narration.
"""

SUGGESTION_PROMPT = """You are helping build a Named Entity Recognition training dataset for fantasy text.

Given the passage below, identify entities matching ONLY these labels:
{label_definitions}

CRITICAL RULES:
- Only suggest a span if the exact text appears verbatim in the passage (same spelling, same case).
- Do not invent or paraphrase entity text — copy it exactly as it appears.
- Do not suggest a span for ordinary narration or generic objects.
- It's fine to suggest zero entities for a label if none are present.
- For TITLE, never include the person's name in the span.

Passage:
\"\"\"
{text}
\"\"\"

Respond with each entity as a JSON object: {{"text": "exact substring from passage", "label": "ONE_OF_THE_LABELS_ABOVE"}}
A JSON array of these objects is fine. No markdown, no explanation, nothing before or after the JSON.

If there are no entities, output an empty array: []"""