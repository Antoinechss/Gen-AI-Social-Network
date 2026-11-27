"""Tables of the `agent` schema: personas and their memory."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Identity,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from genai_social.agents.reasoning.ports import EMBEDDING_DIMENSIONS
from genai_social.db.base import (
    AGENT_SCHEMA,
    Base,
    created_at_column,
    persona_id_column,
)


def _hnsw(table: str, column: str) -> Index:
    """HNSW index for cosine distance (`<=>`) on a vector column."""
    return Index(
        f"ix_{table}_{column}_hnsw",
        column,
        postgresql_using="hnsw",
        postgresql_ops={column: "vector_cosine_ops"},
    )


def _persona_created(table: str) -> Index:
    return Index(f"ix_{table}_persona_id_created_at", "persona_id", "created_at")


class PersonaRow(Base):
    __tablename__ = "personas"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'paused')", name="status"),
        CheckConstraint(
            "archetype IN ('embodied', 'partial', 'faceless')", name="archetype"
        ),
        {"schema": AGENT_SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    handle: Mapped[str] = mapped_column(String(30), unique=True)
    status: Mapped[str] = mapped_column(String(16))
    archetype: Mapped[str] = mapped_column(String(16))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    """The full Persona (model_dump(mode="json")), validated on read and write."""
    schema_version: Mapped[int]
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class PostMemoryRow(Base):
    __tablename__ = "post_memory"
    __table_args__ = (
        CheckConstraint("status IN ('approved', 'rejected')", name="status"),
        _persona_created("post_memory"),
        _hnsw("post_memory", "topic_embedding"),
        {"schema": AGENT_SCHEMA},
    )

    post_id: Mapped[UUID] = mapped_column(primary_key=True)
    persona_id: Mapped[UUID] = persona_id_column()
    topic: Mapped[str] = mapped_column(Text)
    topic_embedding: Mapped[Any] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    status: Mapped[str] = mapped_column(String(16))
    summary: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class ReviewFeedbackRow(Base):
    __tablename__ = "review_feedback"
    __table_args__ = (_persona_created("review_feedback"), {"schema": AGENT_SCHEMA})

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    persona_id: Mapped[UUID] = persona_id_column()
    feedback: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class LifeEventRow(Base):
    __tablename__ = "life_events"
    __table_args__ = (
        _persona_created("life_events"),
        _hnsw("life_events", "embedding"),
        {"schema": AGENT_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    persona_id: Mapped[UUID] = persona_id_column()
    event: Mapped[str] = mapped_column(Text)
    embedding: Mapped[Any] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    request_id: Mapped[UUID | None] = mapped_column(unique=True)
    """The approved post (PublishRequest.request_id) the event comes from, so a
    retried hook logs it once; null for events not tied to a post."""
    created_at: Mapped[datetime] = created_at_column()


class DailyReflectionRow(Base):
    __tablename__ = "daily_reflections"
    __table_args__ = (_persona_created("daily_reflections"), {"schema": AGENT_SCHEMA})

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    persona_id: Mapped[UUID] = persona_id_column()
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    """DailyReflection.model_dump(mode="json")."""
    created_at: Mapped[datetime] = created_at_column()
    """When the reflection was made (the workflow's `at`)."""


class ReplyRow(Base):
    __tablename__ = "replies"
    __table_args__ = (
        UniqueConstraint("persona_id", "comment_id"),
        _persona_created("replies"),
        {"schema": AGENT_SCHEMA},
    )

    reply_id: Mapped[UUID] = mapped_column(primary_key=True)
    persona_id: Mapped[UUID] = persona_id_column()
    comment_id: Mapped[UUID]
    post_id: Mapped[UUID]
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
    """When the reply was published (ReplyRecord.replied_at)."""


class EngagementCursorRow(Base):
    __tablename__ = "engagement_cursors"
    __table_args__ = ({"schema": AGENT_SCHEMA},)

    persona_id: Mapped[UUID] = persona_id_column(primary_key=True)
    cursor: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
