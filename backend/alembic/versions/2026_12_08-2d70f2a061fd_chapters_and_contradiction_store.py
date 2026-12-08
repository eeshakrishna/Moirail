"""chapters and contradiction store

Sessions 9 + 10. A story becomes a container of chapters; every existing
story's text moves into its chapter 1, and its entities and relationships
are linked to that chapter. Adds contradiction_checks (every judged pair)
and contradictions (detected ones, with status and suggestions).

ChromaDB isn't touched here. After upgrading, run scripts/reindex.py so
stored facts carry chapter metadata.

Revision ID: 2d70f2a061fd
Revises: 7a1fba239a04
Create Date: 2026-12-08 08:24:14.705902

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2d70f2a061fd'
down_revision: Union[str, Sequence[str], None] = '7a1fba239a04'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _timestamp(name):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True)


def upgrade() -> None:
    # ── chapters, filled from the existing stories ────────────────────────
    op.create_table(
        "chapters",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("story_id", sa.Integer(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(), nullable=True),
        sa.Column("filename", sa.String(), nullable=True),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("word_count", sa.Integer(), nullable=False),
        _timestamp("created_at"),
        sa.ForeignKeyConstraint(["story_id"], ["stories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("story_id", "number", name="uq_chapters_story_number"),
    )
    op.create_index("ix_chapters_id", "chapters", ["id"])
    op.create_index("ix_chapters_story_id", "chapters", ["story_id"])
    op.execute("""
        INSERT INTO chapters (story_id, number, filename, raw_text, word_count, created_at)
        SELECT id, 1, filename, raw_text, COALESCE(word_count, 0), created_at FROM stories
    """)

    # ── stories become containers ─────────────────────────────────────────
    op.add_column("stories", sa.Column("title", sa.String(), nullable=True))
    op.add_column("stories", _timestamp("updated_at"))
    op.execute("UPDATE stories SET title = filename, updated_at = created_at")
    op.alter_column("stories", "title", nullable=False)
    op.drop_column("stories", "raw_text")
    op.drop_column("stories", "word_count")
    op.drop_column("stories", "filename")

    # ── entities / relationships point at their chapter ───────────────────
    for table in ("entities", "entity_relationships"):
        op.add_column(table, sa.Column("chapter_id", sa.Integer(), nullable=True))
        op.execute(f"""
            UPDATE {table} t SET chapter_id = c.id
            FROM chapters c WHERE c.story_id = t.story_id AND c.number = 1
        """)
        op.alter_column(table, "chapter_id", nullable=False)
        op.create_foreign_key(f"{table}_chapter_id_fkey", table, "chapters",
                              ["chapter_id"], ["id"], ondelete="CASCADE")
        op.create_index(f"ix_{table}_chapter_id", table, ["chapter_id"])

    # ── contradiction store ───────────────────────────────────────────────
    op.create_table(
        "contradiction_checks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("story_id", sa.Integer(), nullable=False),
        sa.Column("pair_key", sa.String(length=64), nullable=False),
        sa.Column("chapter_a_id", sa.Integer(), nullable=False),
        sa.Column("chapter_b_id", sa.Integer(), nullable=False),
        sa.Column("is_contradiction", sa.Boolean(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("model", sa.String(), nullable=True),
        _timestamp("checked_at"),
        sa.ForeignKeyConstraint(["story_id"], ["stories.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["chapter_a_id"], ["chapters.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["chapter_b_id"], ["chapters.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("story_id", "pair_key", name="uq_checks_story_pair"),
    )
    op.create_index("ix_contradiction_checks_id", "contradiction_checks", ["id"])
    op.create_index("ix_contradiction_checks_story_id", "contradiction_checks", ["story_id"])

    op.create_table(
        "contradictions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("story_id", sa.Integer(), nullable=False),
        sa.Column("pair_key", sa.String(length=64), nullable=False),
        sa.Column("chapter_a_id", sa.Integer(), nullable=False),
        sa.Column("chapter_b_id", sa.Integer(), nullable=False),
        sa.Column("sentence_a", sa.Text(), nullable=False),
        sa.Column("sentence_b", sa.Text(), nullable=False),
        sa.Column("fact_a", sa.Text(), nullable=True),
        sa.Column("fact_b", sa.Text(), nullable=True),
        sa.Column("shared_entities", sa.String(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("severity", sa.String(), nullable=True),
        sa.Column("similarity", sa.Float(), nullable=True),
        sa.Column("status", sa.String(), server_default="detected", nullable=False),
        sa.Column("fix_suggestion", sa.Text(), nullable=True),
        sa.Column("plot_direction", sa.Text(), nullable=True),
        sa.Column("recommendation_error", sa.Text(), nullable=True),
        sa.Column("suggestion_status", sa.String(), server_default="pending", nullable=False),
        _timestamp("detected_at"),
        _timestamp("updated_at"),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["story_id"], ["stories.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["chapter_a_id"], ["chapters.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["chapter_b_id"], ["chapters.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("story_id", "pair_key", name="uq_contradictions_story_pair"),
    )
    op.create_index("ix_contradictions_id", "contradictions", ["id"])
    op.create_index("ix_contradictions_story_id", "contradictions", ["story_id"])


def downgrade() -> None:
    op.drop_table("contradictions")
    op.drop_table("contradiction_checks")

    for table in ("entities", "entity_relationships"):
        op.drop_index(f"ix_{table}_chapter_id", table_name=table)
        op.drop_constraint(f"{table}_chapter_id_fkey", table, type_="foreignkey")
        op.drop_column(table, "chapter_id")

    # stories get their text back: chapters joined in order. Entity offsets
    # are only correct for single-chapter stories, the pre-chapter shape.
    op.add_column("stories", sa.Column("filename", sa.String(), nullable=True))
    op.add_column("stories", sa.Column("raw_text", sa.Text(), nullable=True))
    op.add_column("stories", sa.Column("word_count", sa.Integer(), nullable=True))
    op.execute("""
        UPDATE stories s SET
            filename   = COALESCE((SELECT c.filename FROM chapters c
                                   WHERE c.story_id = s.id ORDER BY c.number LIMIT 1), s.title),
            raw_text   = COALESCE((SELECT string_agg(c.raw_text, E'\\n\\n' ORDER BY c.number)
                                   FROM chapters c WHERE c.story_id = s.id), ''),
            word_count = (SELECT SUM(c.word_count) FROM chapters c WHERE c.story_id = s.id)
    """)
    op.alter_column("stories", "filename", nullable=False)
    op.alter_column("stories", "raw_text", nullable=False)
    op.drop_column("stories", "updated_at")
    op.drop_column("stories", "title")
    op.drop_table("chapters")
