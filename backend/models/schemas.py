from pydantic import BaseModel
from typing import List, Optional, Dict, Any
from datetime import datetime


class Entity(BaseModel):
    text: str
    label: str
    start: int
    end: int

    class Config:
        from_attributes = True


class UploadResponse(BaseModel):
    id: int
    filename: str
    word_count: int
    entities: List[Entity]
    message: str


class StoryBase(BaseModel):
    id: int
    filename: str
    word_count: int
    created_at: datetime
    entities: List[Entity]

    class Config:
        from_attributes = True


class GraphNode(BaseModel):
    id: str
    label: str
    connections: int


class GraphEdge(BaseModel):
    source: str
    target: str
    relation: str
    weight: float
    sentence: str


class GraphResponse(BaseModel):
    story_id: int
    node_count: int
    edge_count: int
    nodes: List[GraphNode]
    edges: List[GraphEdge]


# ── Session 7 — Story Coach: style profiler ────────────────────────────────

class StyleProfileSubmit(BaseModel):
    continuation: str
    climax_resolution: str
    character_voice: str


class StyleProfileResponse(BaseModel):
    story_id: int
    style_profile: Dict[str, Any]


class WritingPrompt(BaseModel):
    id: str
    title: str
    prompt: str


class PromptsResponse(BaseModel):
    prompts: List[WritingPrompt]


# ── Session 7 — Story Coach: recommendations on contradictions ────────────

class Contradiction(BaseModel):
    fact_a: str
    fact_b: str
    confidence: float
    reason: str
    severity: str
    similarity: float
    sentence_a: str
    sentence_b: str
    fix_suggestion: Optional[str] = None
    plot_direction: Optional[str] = None
    recommendation_error: Optional[str] = None  # set when suggestions couldn't be generated


class ContradictionResponse(BaseModel):
    story_id: int
    facts_checked: int
    pairs_checked: int          # pairs that reached the LLM (stage 3)
    pairs_skipped: int          # candidate pairs not checked because of the per-request LLM call cap
    llm_errors: int             # how many of those LLM checks failed
    contradictions: List[Contradiction]
    contradiction_count: int
    style_profile_applied: bool