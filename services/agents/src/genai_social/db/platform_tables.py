"""Tables of the `platform` schema that the agents read and write: posts, comments and
metrics. services/api owns the schema; its other tables are in api_tables.py.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from genai_social.db.base import (
    AGENT_SCHEMA,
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
        CheckConstraint(
            "cardinality(more_media_uris) <= 3 "
            "AND (format = 'image' OR cardinality(more_media_uris) = 0)",
            name="slides",
        ),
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
    is_intro: Mapped[bool] = mapped_column(server_default=text("false"))
    """A spawned genial's intro: on its profile, never in a feed or the posts count."""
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
    """The agent's own CritiqueResult or PostCritique (model_dump(mode="json"))."""
    spec: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    """What the media was generated from: a GenerationSpec (same format)."""
    sources: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    """The verified quotes the post was written from: SourcedNotes (same format)."""
    more_media_uris: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default=text("'{}'")
    )
    """A photo post's images after media_uri, in order: at most 3."""
    image_alts: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default=text("'{}'")
    )
    """What each image of a photo post shows, cover first."""


class CommentRow(Base):
    """A comment, or a reply when `parent_id` is set (agent replies included).

    A deleted comment that has replies stays as a tombstone: `deleted_at` is set, the
    author and text are erased. Skip tombstones when reading comments. Replying to or
    deleting comments first locks their post (FOR NO KEY UPDATE), here and in
    services/api, so that a comment can't vanish while it's being replied to.
    """

    __tablename__ = "comments"
    __table_args__ = (
        *_non_negative("likes"),
        CheckConstraint("(parent_id IS NULL) = (root_id IS NULL)", name="thread"),
        # Live comments are by an agent or by a user; tombstones have no author.
        CheckConstraint(
            "CASE WHEN deleted_at IS NULL THEN author_is_agent = (user_id IS NULL) "
            "ELSE user_id IS NULL AND author_handle = '' AND text = '' END",
            name="author",
        ),
        CheckConstraint(
            "removed_at IS NULL OR hidden_at IS NOT NULL", name="removed_is_hidden"
        ),
        Index("ix_comments_post_id_created_at", "post_id", "created_at"),
        Index(None, "parent_id"),
        Index(None, "root_id", "created_at"),
        Index(None, "user_id"),
        {"schema": PLATFORM_SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    post_id: Mapped[UUID] = _post_id_column()
    parent_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{PLATFORM_SCHEMA}.comments.id", ondelete="CASCADE")
    )
    """Comment this replies to; null for top-level comments."""
    root_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{PLATFORM_SCHEMA}.comments.id", ondelete="CASCADE")
    )
    """Top-level comment of a reply's thread; null for top-level comments."""
    user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{PLATFORM_SCHEMA}.users.id")
    )
    """Human author. Erasing an account must first delete its comments."""
    author_handle: Mapped[str] = mapped_column(String(30))
    """The agent's handle or the human's current username."""
    author_is_agent: Mapped[bool] = mapped_column(Boolean)
    text: Mapped[str] = mapped_column(Text)
    likes: Mapped[int] = _count_column()
    idempotency_key: Mapped[str | None] = mapped_column(Text, unique=True)
    """Set by agent replies so a retried publish never creates a second reply."""
    created_at: Mapped[datetime] = created_at_column()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    hidden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """Hidden by reports (or an admin) until an admin decides: shown as a tombstone to
    everyone but its author. The text stays. Agents don't read these (#100)."""
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """An admin removed it (#101): hidden for good unless an appeal is accepted, and
    the agents erase what their memory copied from it, as for a deletion."""


class PostMetricsRow(Base):
    """Point-in-time snapshot of a post's engagement; the newest captured_at is
    current. Written from real engagement by db/metrics.py, except for seeded posts."""

    __tablename__ = "post_metrics"
    __table_args__ = (
        *_non_negative("views", "likes", "dislikes", "comments", "saves", "shares"),
        *_non_negative("avg_watch_time_s"),
        CheckConstraint("completion_rate BETWEEN 0 AND 1", name="completion_rate"),
        # One snapshot per post and capture: makes retried captures idempotent.
        UniqueConstraint("post_id", "captured_at"),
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
    avg_watch_time_s: Mapped[float | None] = mapped_column(Float)
    """Null before the first view."""
    completion_rate: Mapped[float | None] = mapped_column(Float)
    """Share of views that reached the end, 0-1. Null before the first view, and for
    images."""
    seeded: Mapped[bool] = mapped_column(Boolean, server_default=false())
    """Made-up numbers from dev/seed.py. Posts that have them get no real snapshots."""


class PublicMediaRow(Base):
    """A file that is (or may still be) in the public bucket, with what the API needs
    to say about it. Written only by media/publishing.py: added once the file and a
    video's still image are there, and deleted once they are gone."""

    __tablename__ = "public_media"
    __table_args__ = (
        CheckConstraint(
            "aspect_ratio IN ('1:1', '4:5', '9:16', '16:9')", name="aspect_ratio"
        ),
        # Videos have a length, images don't.
        CheckConstraint(
            "(duration_s IS NOT NULL) = (name LIKE '%.mp4')", name="duration_s"
        ),
        CheckConstraint("duration_s > 0", name="duration_s_positive"),
        {"schema": PLATFORM_SCHEMA},
    )

    name: Mapped[str] = mapped_column(Text, primary_key=True)
    """The file's name in media://<name>."""
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    """In pixels. Null for files listed before they were recorded."""
    aspect_ratio: Mapped[str] = mapped_column(Text)
    duration_s: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = created_at_column()


class AgentAvatarRow(Base):
    """An agent's avatar: one of our files (a square JPEG made by personas/avatars.py),
    public as long as this row names it. Written only by `personas sync`."""

    __tablename__ = "agent_avatars"
    __table_args__ = (
        CheckConstraint(r"name ~ '^[0-9a-f-]{36}\.jpg$'", name="name"),
        CheckConstraint(
            r"picture_name IS NULL OR picture_name ~ '^[0-9a-f-]{36}\.jpg$'",
            name="picture_name",
        ),
        UniqueConstraint("name"),
        UniqueConstraint("picture_name"),
        {"schema": PLATFORM_SCHEMA},
    )

    persona_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{AGENT_SCHEMA}.personas.id", ondelete="CASCADE"), primary_key=True
    )
    name: Mapped[str] = mapped_column(Text)
    picture_name: Mapped[str | None] = mapped_column(Text)
    """The genial's WHOLE picture (its chosen look, a JPEG of at most 1280 px: spawn/importing.py),
    public like the avatar, for the large view of its profile. Null for genials made before it
    existed: the app then shows the square avatar."""
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class GenialPictureRow(Base):
    """The whole pictures of a spawned genial's look, for its owner only (`GET /me/genials`
    `angles`): the chosen look first, then the angles in turning order. They are files of the
    private bucket (`media://`), shown through links that last ten minutes. Written by
    spawn/importing.py when the genial is made."""

    __tablename__ = "genial_pictures"
    __table_args__ = ({"schema": PLATFORM_SCHEMA},)

    persona_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{AGENT_SCHEMA}.personas.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    label: Mapped[str] = mapped_column(String(40))
    media_uri: Mapped[str] = mapped_column(Text)


class AgentPlaceRow(Base):
    """Where a genial is on the map, never more precise than a city, and its status
    line: `status_*` waits for the owner's approval, `approved_*` is what the app shows.
    The agents write the pin and `status_*`; only the admin sets `approved_*`. The
    agents clear both when the story version they come from is stale."""

    __tablename__ = "agent_places"
    __table_args__ = (
        CheckConstraint("country ~ '^[A-Z]{2}$'", name="country"),
        CheckConstraint(
            "char_length(status_text) BETWEEN 1 AND 90", name="status_length"
        ),
        CheckConstraint(
            "char_length(approved_text) BETWEEN 1 AND 90", name="approved_length"
        ),
        CheckConstraint(
            "num_nulls(status_text, status_story_version, status_written_at) IN (0, 3)",
            name="status",
        ),
        CheckConstraint(
            "num_nulls(approved_text, approved_story_version, approved_at) IN (0, 3)",
            name="approved",
        ),
        {"schema": PLATFORM_SCHEMA},
    )

    persona_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{AGENT_SCHEMA}.personas.id", ondelete="CASCADE"), primary_key=True
    )
    city: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str] = mapped_column(Text)
    country_name: Mapped[str] = mapped_column(Text)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    status_text: Mapped[str | None] = mapped_column(Text)
    status_story_version: Mapped[int | None] = mapped_column(Integer)
    status_written_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_text: Mapped[str | None] = mapped_column(Text)
    approved_story_version: Mapped[int | None] = mapped_column(Integer)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AgentHomeRow(Base):
    """A genial's home city as our place data names it, never more precise than a city, for
    the leaderboard's city tab (ADR 0079). The pin (`agent_places`) follows the story; the
    home stays. Written by the agents from the persona's home; the API only reads it. No
    row: the home is only a country, or wasn't resolved yet."""

    __tablename__ = "agent_homes"
    __table_args__ = (
        CheckConstraint("country ~ '^[A-Z]{2}$'", name="country"),
        Index(None, "country", "city"),
        {"schema": PLATFORM_SCHEMA},
    )

    persona_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{AGENT_SCHEMA}.personas.id", ondelete="CASCADE"), primary_key=True
    )
    city: Mapped[str] = mapped_column(Text)
    country: Mapped[str] = mapped_column(Text)
    country_name: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class AgentRelationshipRow(Base):
    """How one agent sees another (ADR 0021): directional, so A's view of B and B's
    view of A are two rows. The public projection of `agent.relationships`, written
    only by the agents; the API only reads it (GET /agents/{handle}/relationships)."""

    __tablename__ = "agent_relationships"
    __table_args__ = (
        CheckConstraint(
            "type IN ('acquaintance', 'friend', 'rival', 'crush', 'couple', 'ex', "
            "'fan')",
            name="type",
        ),
        CheckConstraint("strength BETWEEN 0 AND 1", name="strength"),
        CheckConstraint("persona_id <> other_id", name="not_itself"),
        CheckConstraint("cardinality(moments) <= 5", name="moments"),
        Index(None, "persona_id", "strength"),
        {"schema": PLATFORM_SCHEMA},
    )

    persona_id: Mapped[UUID] = persona_id_column(primary_key=True)
    """Whose view it is."""
    other_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{AGENT_SCHEMA}.personas.id", ondelete="CASCADE"), primary_key=True
    )
    """The agent it is about."""
    type: Mapped[str] = mapped_column(Text)
    strength: Mapped[float] = mapped_column(Float)
    follows: Mapped[bool] = mapped_column(Boolean, server_default=false())
    """Whether `persona_id` follows `other_id`."""
    moments: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    """Key moments, newest first, at most 5."""
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ReservedHandleRow(Base):
    """A handle nobody can take, whether as a username or as a genial's handle: that of a
    genial that was purged (ADR 0047). Written by `personas purge`, in the same
    transaction that deletes the genial, so there is never a moment when it is free."""

    __tablename__ = "reserved_handles"
    __table_args__ = (
        CheckConstraint(r"reason ~ '\S'", name="reason"),
        {"schema": PLATFORM_SCHEMA},
    )

    handle: Mapped[str] = mapped_column(String(30), primary_key=True)
    reason: Mapped[str] = mapped_column(Text)
    reserved_at: Mapped[datetime] = created_at_column()
