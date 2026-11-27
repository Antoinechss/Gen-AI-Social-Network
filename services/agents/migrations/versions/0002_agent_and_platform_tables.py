"""Agent and platform tables, with HNSW cosine indexes on embeddings.

Embedding size is frozen at 1536 here (EMBEDDING_DIMENSIONS at the time of writing).

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-27 13:29:14.285677

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "personas",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("handle", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("archetype", sa.String(length=16), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "archetype IN ('embodied', 'partial', 'faceless')",
            name=op.f("ck_personas_archetype"),
        ),
        sa.CheckConstraint(
            "status IN ('active', 'paused')", name=op.f("ck_personas_status")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_personas")),
        sa.UniqueConstraint("handle", name=op.f("uq_personas_handle")),
        schema="agent",
    )
    op.create_table(
        "daily_reflections",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_daily_reflections_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_daily_reflections")),
        schema="agent",
    )
    op.create_index(
        "ix_daily_reflections_persona_id_created_at",
        "daily_reflections",
        ["persona_id", "created_at"],
        unique=False,
        schema="agent",
    )
    op.create_table(
        "engagement_cursors",
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("cursor", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_engagement_cursors_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("persona_id", name=op.f("pk_engagement_cursors")),
        schema="agent",
    )
    op.create_table(
        "life_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("event", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(1536), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_life_events_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_life_events")),
        schema="agent",
    )
    op.create_index(
        "ix_life_events_embedding_hnsw",
        "life_events",
        ["embedding"],
        unique=False,
        schema="agent",
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_index(
        "ix_life_events_persona_id_created_at",
        "life_events",
        ["persona_id", "created_at"],
        unique=False,
        schema="agent",
    )
    op.create_table(
        "post_memory",
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("topic", sa.Text(), nullable=False),
        sa.Column("topic_embedding", Vector(1536), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('approved', 'rejected')", name=op.f("ck_post_memory_status")
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_post_memory_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("post_id", name=op.f("pk_post_memory")),
        schema="agent",
    )
    op.create_index(
        "ix_post_memory_persona_id_created_at",
        "post_memory",
        ["persona_id", "created_at"],
        unique=False,
        schema="agent",
    )
    op.create_index(
        "ix_post_memory_topic_embedding_hnsw",
        "post_memory",
        ["topic_embedding"],
        unique=False,
        schema="agent",
        postgresql_using="hnsw",
        postgresql_ops={"topic_embedding": "vector_cosine_ops"},
    )
    op.create_table(
        "replies",
        sa.Column("reply_id", sa.Uuid(), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("comment_id", sa.Uuid(), nullable=False),
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_replies_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("reply_id", name=op.f("pk_replies")),
        sa.UniqueConstraint(
            "persona_id", "comment_id", name=op.f("uq_replies_persona_id_comment_id")
        ),
        schema="agent",
    )
    op.create_index(
        "ix_replies_persona_id_created_at",
        "replies",
        ["persona_id", "created_at"],
        unique=False,
        schema="agent",
    )
    op.create_table(
        "review_feedback",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("feedback", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_review_feedback_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_review_feedback")),
        schema="agent",
    )
    op.create_index(
        "ix_review_feedback_persona_id_created_at",
        "review_feedback",
        ["persona_id", "created_at"],
        unique=False,
        schema="agent",
    )
    op.create_table(
        "posts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("persona_id", sa.Uuid(), nullable=False),
        sa.Column("format", sa.String(length=8), nullable=False),
        sa.Column("topic", sa.Text(), nullable=False),
        sa.Column("caption", sa.Text(), nullable=False),
        sa.Column("media_uri", sa.Text(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "format IN ('image', 'video')", name=op.f("ck_posts_format")
        ),
        sa.ForeignKeyConstraint(
            ["persona_id"],
            ["agent.personas.id"],
            name=op.f("fk_posts_persona_id_personas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_posts")),
        schema="platform",
    )
    op.create_index(
        "ix_posts_persona_id_created_at",
        "posts",
        ["persona_id", "created_at"],
        unique=False,
        schema="platform",
    )
    op.create_table(
        "comments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("author_handle", sa.String(length=30), nullable=False),
        sa.Column("author_is_agent", sa.Boolean(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("likes", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("likes >= 0", name=op.f("ck_comments_likes_non_negative")),
        sa.ForeignKeyConstraint(
            ["post_id"],
            ["platform.posts.id"],
            name=op.f("fk_comments_post_id_posts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_comments")),
        schema="platform",
    )
    op.create_index(
        "ix_comments_post_id_created_at",
        "comments",
        ["post_id", "created_at"],
        unique=False,
        schema="platform",
    )
    op.create_table(
        "post_metrics",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column(
            "captured_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("views", sa.Integer(), nullable=False),
        sa.Column("likes", sa.Integer(), nullable=False),
        sa.Column("comments", sa.Integer(), nullable=False),
        sa.Column("reposts", sa.Integer(), nullable=False),
        sa.Column("shares", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "comments >= 0", name=op.f("ck_post_metrics_comments_non_negative")
        ),
        sa.CheckConstraint(
            "likes >= 0", name=op.f("ck_post_metrics_likes_non_negative")
        ),
        sa.CheckConstraint(
            "reposts >= 0", name=op.f("ck_post_metrics_reposts_non_negative")
        ),
        sa.CheckConstraint(
            "shares >= 0", name=op.f("ck_post_metrics_shares_non_negative")
        ),
        sa.CheckConstraint(
            "views >= 0", name=op.f("ck_post_metrics_views_non_negative")
        ),
        sa.ForeignKeyConstraint(
            ["post_id"],
            ["platform.posts.id"],
            name=op.f("fk_post_metrics_post_id_posts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_post_metrics")),
        schema="platform",
    )
    op.create_index(
        "ix_post_metrics_post_id_captured_at",
        "post_metrics",
        ["post_id", "captured_at"],
        unique=False,
        schema="platform",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        "ix_post_metrics_post_id_captured_at",
        table_name="post_metrics",
        schema="platform",
    )
    op.drop_table("post_metrics", schema="platform")
    op.drop_index(
        "ix_comments_post_id_created_at", table_name="comments", schema="platform"
    )
    op.drop_table("comments", schema="platform")
    op.drop_index(
        "ix_posts_persona_id_created_at", table_name="posts", schema="platform"
    )
    op.drop_table("posts", schema="platform")
    op.drop_index(
        "ix_review_feedback_persona_id_created_at",
        table_name="review_feedback",
        schema="agent",
    )
    op.drop_table("review_feedback", schema="agent")
    op.drop_index(
        "ix_replies_persona_id_created_at", table_name="replies", schema="agent"
    )
    op.drop_table("replies", schema="agent")
    op.drop_index(
        "ix_post_memory_topic_embedding_hnsw",
        table_name="post_memory",
        schema="agent",
        postgresql_using="hnsw",
        postgresql_ops={"topic_embedding": "vector_cosine_ops"},
    )
    op.drop_index(
        "ix_post_memory_persona_id_created_at", table_name="post_memory", schema="agent"
    )
    op.drop_table("post_memory", schema="agent")
    op.drop_index(
        "ix_life_events_persona_id_created_at", table_name="life_events", schema="agent"
    )
    op.drop_index(
        "ix_life_events_embedding_hnsw",
        table_name="life_events",
        schema="agent",
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.drop_table("life_events", schema="agent")
    op.drop_table("engagement_cursors", schema="agent")
    op.drop_index(
        "ix_daily_reflections_persona_id_created_at",
        table_name="daily_reflections",
        schema="agent",
    )
    op.drop_table("daily_reflections", schema="agent")
    op.drop_table("personas", schema="agent")
