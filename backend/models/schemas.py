from datetime import date, datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel


class Entity(BaseModel):
    text: str
    label: str
    start: int
    end: int

    class Config:
        from_attributes = True


# ── stories and chapters (Session 9) ───────────────────────────────────────

class StoryCreate(BaseModel):
    title: str


class ChapterSummary(BaseModel):
    id: int
    number: int
    title: Optional[str] = None
    filename: Optional[str] = None
    word_count: int
    created_at: datetime

    class Config:
        from_attributes = True


class ChapterDetail(ChapterSummary):
    raw_text: str
    entities: List[Entity]


JobKind = Literal["chapter", "scan"]
JobStatus = Literal["queued", "running", "succeeded", "failed"]


class JobOut(BaseModel):
    """
    A background job. `stages` lists the real steps of this kind of job in
    order; `stage` is the one running now (null while queued). `progress`
    holds counts as they become known: entities, sentences, relationships,
    statements, facts, pairs_checked, remaining, contradictions_found,
    llm_errors. On a succeeded job, `error` is a warning (e.g. the scan
    stopped early); on a failed one, the reason.
    """
    id: int
    story_id: int
    kind: JobKind
    status: JobStatus
    stage: Optional[str] = None
    stages: List[str]
    chapter_id: Optional[int] = None
    chapter_number: Optional[int] = None
    progress: Dict[str, int]
    error: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None


class StorySummary(BaseModel):
    id: int
    title: str
    created_at: datetime
    updated_at: Optional[datetime] = None
    chapter_count: int
    word_count: int
    contradiction_counts: Dict[str, int]   # by status
    latest_job: Optional[JobOut] = None


class StoryDetail(StorySummary):
    chapters: List[ChapterSummary]
    active_jobs: List[JobOut] = []


class ChapterUploadResponse(BaseModel):
    """202: the chapter text is stored; the job indexes and checks it."""
    story_id: int
    chapter: ChapterSummary
    job: JobOut
    message: str


class UploadResponse(BaseModel):
    """POST /upload: creates a one-chapter story in a single call (202)."""
    id: int                 # story id
    chapter_id: int
    filename: str
    word_count: int
    job: JobOut
    message: str


# ── graph ──────────────────────────────────────────────────────────────────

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


# ── contradictions (Sessions 9 + 10, Story Coach suggestions) ─────────────

ContradictionStatus = Literal["detected", "confirmed", "resolved", "ignored"]
SuggestionStatus = Literal["pending", "accepted", "rejected"]


class ContradictionOut(BaseModel):
    id: int
    story_id: int
    chapter_a: int
    chapter_b: int
    label: str                       # e.g. "Chapter 1 vs Chapter 3"
    title: str                       # short name for the inconsistency
    category: str                    # location / timeline / ability / relationship / character / world_rule / object / other
    sentence_a: str
    sentence_b: str
    fact_a: Optional[str] = None
    fact_b: Optional[str] = None
    shared_entities: Optional[str] = None
    confidence: float
    reason: Optional[str] = None
    severity: Optional[str] = None
    similarity: Optional[float] = None
    status: ContradictionStatus
    fix_suggestion: Optional[str] = None
    plot_direction: Optional[str] = None
    recommendation_error: Optional[str] = None   # set when suggestions couldn't be generated
    suggestion_status: SuggestionStatus
    detected_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None


class ContradictionList(BaseModel):
    story_id: int
    counts: Dict[str, int]           # by status, over the whole story
    contradictions: List[ContradictionOut]


class ScanResponse(BaseModel):
    story_id: int
    chapter: Optional[int] = None    # set if the scan was limited to one chapter
    pairs_checked: int               # sentence pairs judged by the LLM in this scan
    llm_errors: int                  # pairs whose check failed (still unchecked)
    remaining: int                   # unchecked candidate pairs left; scan again to continue
    new_contradictions: List[ContradictionOut]


class ContradictionUpdate(BaseModel):
    status: Optional[ContradictionStatus] = None
    suggestion_status: Optional[SuggestionStatus] = None


class ChapterStats(BaseModel):
    number: int
    title: Optional[str] = None
    word_count: int
    contradictions: int              # involving this chapter, any status except ignored
    per_1k_words: float


class TimelinePoint(BaseModel):
    day: date
    detected: int
    resolved: int


class ContradictionStats(BaseModel):
    story_id: int
    by_status: Dict[str, int]
    open: int                        # detected + confirmed
    pairs_checked: int               # total verdicts stored
    by_chapter: List[ChapterStats]
    timeline: List[TimelinePoint]
