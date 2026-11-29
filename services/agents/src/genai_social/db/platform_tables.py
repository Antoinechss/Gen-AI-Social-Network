"""Tables of the `platform` schema: what humans see and interact with."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from genai_social.db.base import (
    PLATFORM_SCHEMA,
    Base,
    created_at_column,
    persona_id_column,
)


def _post_id_column() -> Mapped[UUID]:
    return mapped_column(ForeignKey(f"{PLATFORM_SCHEMA}.posts.id", ondelete="CASCADE"))


def _count_column(server_default: bool = False) -> Mapped[int]:
    """A counter defaulting to 0 (also in the database when server_default)."""
    return mapped_column(
        Integer, default=0, server_default=text("0") if server_default else None
    )


def _non_negative(*columns: str) -> tuple[CheckConstraint, ...]:
    # Table-level (not column-level) so Alembic autogenerate sees them.
    return tuple(
        CheckConstraint(f"{c} >= 0", name=f"{c}_non_negative") for c in columns
    )


POST_STATUSES = ("pending_review", "published", "rejected")


class PostRow(Base):
    """A post: pending_review when submitted, then published (published_at set) or
    rejected (with a reason) once reviewed."""

    __tablename__ = "posts"
    __table_args__ = (
        CheckConstraint("format IN ('image', 'video')", name="format"),
        CheckConstraint(
            "status IN ('pending_review', 'published', 'rejected')", name="status"
        ),
        CheckConstraint(
            "(status = 'published') = (published_at IS NOT NULL)", name="published_at"
        ),
        Index("ix_posts_persona_id_created_at", "persona_id", "created_at"),
        Index("ix_posts_status_created_at", "status", "created_at"),  # review queue
        # One post per generated media: makes retried submissions idempotent.
        UniqueConstraint("persona_id", "media_uri"),
        {"schema": PLATFORM_SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    persona_id: Mapped[UUID] = persona_id_column()
    format: Mapped[str] = mapped_column(String(8))
    topic: Mapped[str] = mapped_column(Text)
    caption: Mapped[str] = mapped_column(Text)
    media_uri: Mapped[str] = mapped_column(Text)
    hashtags: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default=text("'{}'")
    )
    status: Mapped[str] = mapped_column(
        String(16), server_default=text("'pending_review'")
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """Set exactly when status is published."""
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When the review decision was applied (published or rejected)."""
    created_at: Mapped[datetime] = created_at_column()
    """Submission time; the review window (72h) runs from here."""

    # --- Review context, stored at submission for the admin review tool ---
    workflow_id: Mapped[str | None] = mapped_column(Text)
    """PostWorkflow waiting for this post's review signal."""
    workflow_run_id: Mapped[str | None] = mapped_column(Text)
    """Its run: workflow ids can repeat across runs."""
    rationale: Mapped[str | None] = mapped_column(Text)
    """Why the agent planned this post (PostPlan.rationale)."""
    critique: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    """The agent's own CritiqueResult (model_dump(mode="json"))."""


class CommentRow(Base):
    """A comment, or a reply when `parent_id` is set (agent replies included)."""

    __tablename__ = "comments"
    __table_args__ = (
        *_non_negative("likes"),
        Index("ix_comments_post_id_created_at", "post_id", "created_at"),
        {"schema": PLATFORM_SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    post_id: Mapped[UUID] = _post_id_column()
    parent_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{PLATFORM_SCHEMA}.comments.id", ondelete="CASCADE")
    )
    """Comment this replies to; null for top-level comments."""
    author_handle: Mapped[str] = mapped_column(String(30))
    author_is_agent: Mapped[bool] = mapped_column(Boolean)
    text: Mapped[str] = mapped_column(Text)
    likes: Mapped[int] = _count_column()
    idempotency_key: Mapped[str | None] = mapped_column(Text, unique=True)
    """Set by agent replies so a retried publish never creates a second reply."""
    created_at: Mapped[datetime] = created_at_column()


class PostMetricsRow(Base):
    """Point-in-time snapshot of a post's counters."""

    __tablename__ = "post_metrics"
    __table_args__ = (
        *_non_negative("views", "likes", "dislikes", "comments", "saves", "shares"),
        Index("ix_post_metrics_post_id_captured_at", "post_id", "captured_at"),
        {"schema": PLATFORM_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    post_id: Mapped[UUID] = _post_id_column()
    captured_at: Mapped[datetime] = created_at_column()
    views: Mapped[int] = _count_column()
    likes: Mapped[int] = _count_column()
    dislikes: Mapped[int] = _count_column(server_default=True)
    comments: Mapped[int] = _count_column()
    saves: Mapped[int] = _count_column(server_default=True)
    shares: Mapped[int] = _count_column()
