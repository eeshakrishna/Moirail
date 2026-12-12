from sqlalchemy import (
    Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from models.database import Base

# Contradiction.status values (Session 10)
CONTRADICTION_STATUSES = ("detected", "confirmed", "resolved", "ignored")
# Contradiction.suggestion_status values (Session 7 Part B: accept / reject)
SUGGESTION_STATUSES = ("pending", "accepted", "rejected")


def _cascade():
    return dict(cascade="all, delete", passive_deletes=True)


class Story(Base):
    """A book or story world. Its text lives in chapters."""
    __tablename__ = "stories"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    chapters = relationship("Chapter", back_populates="story", order_by="Chapter.number", **_cascade())
    entities = relationship("Entity", back_populates="story", **_cascade())
    relationships = relationship("EntityRelationship", back_populates="story", **_cascade())
    contradictions = relationship("Contradiction", back_populates="story", **_cascade())
    style_profile = relationship("StyleProfile", back_populates="story", uselist=False, **_cascade())
    jobs = relationship("Job", order_by="Job.id.desc()", **_cascade())


class Chapter(Base):
    """One uploaded chapter. Numbers are unique within a story."""
    __tablename__ = "chapters"
    __table_args__ = (UniqueConstraint("story_id", "number", name="uq_chapters_story_number"),)

    id = Column(Integer, primary_key=True, index=True)
    story_id = Column(Integer, ForeignKey("stories.id", ondelete="CASCADE"), nullable=False, index=True)
    number = Column(Integer, nullable=False)
    title = Column(String)
    filename = Column(String)
    raw_text = Column(Text, nullable=False)
    word_count = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    story = relationship("Story", back_populates="chapters")
    entities = relationship("Entity", back_populates="chapter", **_cascade())
    relationships = relationship("EntityRelationship", back_populates="chapter", **_cascade())


class Entity(Base):
    __tablename__ = "entities"

    id = Column(Integer, primary_key=True, index=True)
    story_id = Column(Integer, ForeignKey("stories.id", ondelete="CASCADE"), nullable=False)
    chapter_id = Column(Integer, ForeignKey("chapters.id", ondelete="CASCADE"), nullable=False, index=True)
    text = Column(String, nullable=False)
    label = Column(String, nullable=False)
    start = Column(Integer)   # character offsets within the chapter text
    end = Column(Integer)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    story = relationship("Story", back_populates="entities")
    chapter = relationship("Chapter", back_populates="entities")


class EntityRelationship(Base):
    __tablename__ = "entity_relationships"

    id = Column(Integer, primary_key=True, index=True)
    story_id = Column(Integer, ForeignKey("stories.id", ondelete="CASCADE"), nullable=False)
    chapter_id = Column(Integer, ForeignKey("chapters.id", ondelete="CASCADE"), nullable=False, index=True)
    source_entity = Column(String, nullable=False)
    source_label = Column(String, nullable=False)
    target_entity = Column(String, nullable=False)
    target_label = Column(String, nullable=False)
    relation_type = Column(String, nullable=False)  # CO_OCCURS, LOCATED_IN, etc
    sentence = Column(Text)                          # the sentence they appeared in
    weight = Column(Float, default=1.0)              # how often this pair appears
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    story = relationship("Story", back_populates="relationships")
    chapter = relationship("Chapter", back_populates="relationships")


class ContradictionCheck(Base):
    """
    Every sentence pair the LLM has judged, positive or not, so the same pair
    is never sent twice (Session 10). Deleting or replacing either chapter
    deletes the check, so the new text gets checked again.
    """
    __tablename__ = "contradiction_checks"
    __table_args__ = (UniqueConstraint("story_id", "pair_key", name="uq_checks_story_pair"),)

    id = Column(Integer, primary_key=True, index=True)
    story_id = Column(Integer, ForeignKey("stories.id", ondelete="CASCADE"), nullable=False, index=True)
    pair_key = Column(String(64), nullable=False)
    chapter_a_id = Column(Integer, ForeignKey("chapters.id", ondelete="CASCADE"), nullable=False)
    chapter_b_id = Column(Integer, ForeignKey("chapters.id", ondelete="CASCADE"), nullable=False)
    is_contradiction = Column(Boolean, nullable=False)
    confidence = Column(Float)
    model = Column(String)
    checked_at = Column(DateTime(timezone=True), server_default=func.now())


class Contradiction(Base):
    """A detected contradiction, with its review status and Story Coach suggestions."""
    __tablename__ = "contradictions"
    __table_args__ = (UniqueConstraint("story_id", "pair_key", name="uq_contradictions_story_pair"),)

    id = Column(Integer, primary_key=True, index=True)
    story_id = Column(Integer, ForeignKey("stories.id", ondelete="CASCADE"), nullable=False, index=True)
    pair_key = Column(String(64), nullable=False)
    chapter_a_id = Column(Integer, ForeignKey("chapters.id", ondelete="CASCADE"), nullable=False)
    chapter_b_id = Column(Integer, ForeignKey("chapters.id", ondelete="CASCADE"), nullable=False)
    sentence_a = Column(Text, nullable=False)
    sentence_b = Column(Text, nullable=False)
    fact_a = Column(Text)
    fact_b = Column(Text)
    shared_entities = Column(String)
    title = Column(String)
    category = Column(String)   # services.contradiction.CATEGORIES
    confidence = Column(Float, nullable=False)
    reason = Column(Text)
    severity = Column(String)
    similarity = Column(Float)

    status = Column(String, nullable=False, default="detected", server_default="detected")
    fix_suggestion = Column(Text)
    plot_direction = Column(Text)
    recommendation_error = Column(Text)
    suggestion_status = Column(String, nullable=False, default="pending", server_default="pending")

    detected_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    resolved_at = Column(DateTime(timezone=True))

    story = relationship("Story", back_populates="contradictions")
    chapter_a = relationship("Chapter", foreign_keys=[chapter_a_id])
    chapter_b = relationship("Chapter", foreign_keys=[chapter_b_id])


JOB_STATUSES = ("queued", "running", "succeeded", "failed")
# The stages a job really goes through, in order. Only real steps are listed:
# the frontend shows exactly these, so progress is never invented.
JOB_STAGES = {
    "chapter": ("entities", "relationships", "facts", "contradictions"),
    "scan": ("contradictions",),
}


class Job(Base):
    """
    Background processing for a chapter upload (index + contradiction scan)
    or a whole-story scan. Polled by the frontend's analysis screen.
    `progress` is JSON with real counts: entities, sentences, relationships,
    statements, facts, pairs_checked, remaining, contradictions_found, llm_errors.
    """
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, index=True)
    story_id = Column(Integer, ForeignKey("stories.id", ondelete="CASCADE"), nullable=False, index=True)
    chapter_id = Column(Integer, ForeignKey("chapters.id", ondelete="SET NULL"))
    chapter_number = Column(Integer)
    kind = Column(String, nullable=False)                   # chapter / scan
    status = Column(String, nullable=False, default="queued", server_default="queued")
    stage = Column(String)
    progress_json = Column(Text, nullable=False, default="{}", server_default="{}")
    error = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    finished_at = Column(DateTime(timezone=True))


class StyleProfile(Base):
    """
    Session 7 — Story Coach writing style profiler.

    Scoped per-story for now (not per-user) since auth (Session 11)
    doesn't exist yet. One profile per story; re-submitting overwrites it.
    """
    __tablename__ = "style_profiles"

    id = Column(Integer, primary_key=True, index=True)
    story_id = Column(Integer, ForeignKey("stories.id", ondelete="CASCADE"), unique=True, nullable=False)

    # raw prompt responses, kept for re-analysis / debugging
    continuation_response = Column(Text, nullable=False)
    climax_response = Column(Text, nullable=False)
    character_voice_response = Column(Text, nullable=False)

    # LLM-inferred style profile, stored as JSON text
    style_profile_json = Column(Text, nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    story = relationship("Story", back_populates="style_profile")
