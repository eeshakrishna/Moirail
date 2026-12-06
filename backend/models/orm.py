from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, Float
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from models.database import Base


class Story(Base):
    __tablename__ = "stories"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String, nullable=False)
    raw_text = Column(Text, nullable=False)
    word_count = Column(Integer)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    entities = relationship("Entity", back_populates="story", cascade="all, delete", passive_deletes=True)
    relationships = relationship("EntityRelationship", back_populates="story", cascade="all, delete", passive_deletes=True)
    style_profile = relationship(
        "StyleProfile", back_populates="story", cascade="all, delete", uselist=False,
        passive_deletes=True
    )


class Entity(Base):
    __tablename__ = "entities"

    id = Column(Integer, primary_key=True, index=True)
    story_id = Column(Integer, ForeignKey("stories.id", ondelete="CASCADE"), nullable=False)
    text = Column(String, nullable=False)
    label = Column(String, nullable=False)
    start = Column(Integer)
    end = Column(Integer)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    story = relationship("Story", back_populates="entities")


class EntityRelationship(Base):
    __tablename__ = "entity_relationships"

    id = Column(Integer, primary_key=True, index=True)
    story_id = Column(Integer, ForeignKey("stories.id", ondelete="CASCADE"), nullable=False)
    source_entity = Column(String, nullable=False)
    source_label = Column(String, nullable=False)
    target_entity = Column(String, nullable=False)
    target_label = Column(String, nullable=False)
    relation_type = Column(String, nullable=False)  # CO_OCCURS, LOCATED_IN, etc
    sentence = Column(Text)                          # the sentence they appeared in
    weight = Column(Float, default=1.0)              # how often this pair appears
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    story = relationship("Story", back_populates="relationships")


class StyleProfile(Base):
    """
    Session 7 — Story Coach writing style profiler.

    Scoped per-story for now (not per-user) since auth (Session 10)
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
    # e.g. {"tone": "...", "pacing": "...", "vocabulary": "...", "sentence_style": "...", "themes": [...]}
    style_profile_json = Column(Text, nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    story = relationship("Story", back_populates="style_profile")