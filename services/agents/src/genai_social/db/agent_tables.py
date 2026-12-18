"""Tables of the `agent` schema: personas and their memory."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from genai_social.agents.reasoning.ports import EMBEDDING_DIMENSIONS
from genai_social.db.base import (
    AGENT_SCHEMA,
    PLATFORM_SCHEMA,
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
        Index(
            None, "owner_user_id", postgresql_where=text("owner_user_id IS NOT NULL")
        ),
        CheckConstraint(
            r"(archived_at IS NULL AND archived_by IS NULL AND archived_reason IS NULL) "
            r"OR (archived_at IS NOT NULL AND coalesce(archived_by ~ '\S', false) "
            r"AND coalesce(archived_reason ~ '\S', false))",
            name="archive_complete",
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
    owner_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{PLATFORM_SCHEMA}.users.id", ondelete="SET NULL")
    )
    """The person who spawned this genial; none for a house genial, or once they erase
    their account. Set at spawn, never by `personas sync`."""
    owner_show_credit: Mapped[bool] = mapped_column(server_default=true())
    """Whether the genial says "spawned by" with the owner's username."""
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    """Archived (reversible): hidden from the API's public lists, schedules stopped.
    Outside `data`, so that `personas sync` never undoes it."""
    archived_by: Mapped[str | None] = mapped_column(Text, default=None)
    archived_reason: Mapped[str | None] = mapped_column(Text, default=None)
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    """When the genial became visible: now() for a house genial, NULL for a spawned one
    until its owner approves its intro. Outside `data`, so that `personas sync` never
    changes it (docs/plans/spawn-wiring.md, PR 5)."""


class PersonaPauseRow(Base):
    """An agent the admin paused (#167). Its own table, so that `personas sync`, which
    replaces a persona, never undoes it. Schedule sync keeps these agents' schedules
    paused."""

    __tablename__ = "persona_pauses"
    __table_args__ = (
        CheckConstraint(r"reason ~ '\S'", name="reason"),
        {"schema": AGENT_SCHEMA},
    )

    persona_id: Mapped[UUID] = persona_id_column(primary_key=True)
    reason: Mapped[str] = mapped_column(Text)
    paused_by: Mapped[str] = mapped_column(Text)
    paused_at: Mapped[datetime] = created_at_column()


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
    topic_embedding: Mapped[Any | None] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    """Null when a daily budget stopped the embedding call (topic dedup skips it)."""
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
    embedding: Mapped[Any | None] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    """Null when a daily budget stopped the embedding call."""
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


class CostEventRow(Base):
    """One paid call: its worst case while in flight, then its real cost. The budgets
    and the admin tool's Costs page read nothing else."""

    __tablename__ = "cost_events"
    __table_args__ = (
        CheckConstraint(
            "category IN ('llm', 'embedding', 'image', 'video')", name="category"
        ),
        CheckConstraint(
            "outcome IN ('published', 'rejected', 'dropped', 'failed')", name="outcome"
        ),
        CheckConstraint("cost_usd >= 0", name="cost_usd_non_negative"),
        Index(None, "ts"),
        Index(None, "persona_id", "ts"),
        Index(None, "workflow_id", "run_id"),
        Index(None, "spawn_id", postgresql_where=text("spawn_id IS NOT NULL")),
        {"schema": AGENT_SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    """The call id: one event per call."""
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    """When the call was about to be sent. Decides its price and budget period."""
    category: Mapped[str] = mapped_column(String(16))
    provider: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    tier: Mapped[str | None] = mapped_column(Text)
    persona_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{AGENT_SCHEMA}.personas.id", ondelete="SET NULL")
    )
    """Kept (as null) when the persona is deleted: it still counts globally."""
    workflow_id: Mapped[str | None] = mapped_column(Text)
    run_id: Mapped[str | None] = mapped_column(Text)
    spawn_id: Mapped[UUID | None] = mapped_column()
    """The spawn this call was made for (docs/plans/spawn-wiring.md): it counts in the spawn
    pool and not in the agents' budgets. No foreign key: the spawn is the API's row."""
    step: Mapped[str] = mapped_column(Text)
    units: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))
    """The fields of prices.Units that were used. Empty until settled."""
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(16, 10))
    """What counts: reported_usd if there is one, otherwise computed_usd (the highest of
    the two for media). The worst case until settled."""
    computed_usd: Mapped[Decimal | None] = mapped_column(Numeric(16, 10))
    """From config/prices.toml."""
    reported_usd: Mapped[Decimal | None] = mapped_column(Numeric(16, 10))
    """From LiteLLM, or worked out from the media provider's billing units."""
    price_date: Mapped[date | None] = mapped_column(Date)
    """effective_from of the price behind computed_usd."""
    mismatch: Mapped[bool] = mapped_column(Boolean, server_default=false())
    """computed_usd and reported_usd are more than 5% apart."""
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """Null while in flight, or if the call's result was never known."""
    outcome: Mapped[str | None] = mapped_column(String(16))
    """What became of the run's post, set when the run ends. Null for other runs."""
    langfuse_trace_id: Mapped[str | None] = mapped_column(Text)
    demo: Mapped[bool] = mapped_column(Boolean, server_default=false())
    """Made up by dev/seed_costs.py: never counted in budgets or real totals."""


class MediaJobRow(Base):
    """A paid job sent to a media provider, saved before it's sent so that a retry
    never pays twice. Its cost is the event with the same id in cost_events. Failed and
    moderated jobs are kept. See genai_social.media.jobs.MediaJob."""

    __tablename__ = "media_jobs"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('image', 'video', 'voice', 'speech', 'music')", name="kind"
        ),
        CheckConstraint(
            "status IN ('sending', 'sent', 'generated', 'stored', 'failed', "
            "'moderated')",
            name="status",
        ),
        Index(None, "key", "started_at"),
        {"schema": AGENT_SCHEMA},
    )

    call_id: Mapped[UUID] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(Text)
    persona_id: Mapped[UUID] = persona_id_column()
    provider: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(8))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16))
    ref: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))
    output: Mapped[str | None] = mapped_column(Text)
    """The provider's temporary URL, or the voice id: never stored with a post."""
    reported_usd: Mapped[Decimal | None] = mapped_column(Numeric(16, 10))
    media_uri: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    can_retry: Mapped[bool] = mapped_column(Boolean, server_default=false())


class MusicTrackRow(Base):
    """A long track of one genial's music pool (ADR 0046): made by the music model, kept in
    our private storage, and cut into windows for its videos."""

    __tablename__ = "music_tracks"
    __table_args__ = (Index(None, "persona_id", "created_at"), {"schema": AGENT_SCHEMA})

    id: Mapped[UUID] = mapped_column(primary_key=True)
    persona_id: Mapped[UUID] = persona_id_column()
    media_uri: Mapped[str] = mapped_column(Text)
    """Ours (`media://`, mp3): never the provider's temporary URL."""
    seconds: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    bpm: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    phase_s: Mapped[Decimal] = mapped_column(Numeric(7, 3))
    """Where its first beat falls."""
    bar_db: Mapped[list[float]] = mapped_column(JSONB)
    """The level of each bar, from the first beat: what makes a window steady."""
    mood: Mapped[str] = mapped_column(String(16))
    family: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[datetime] = created_at_column()


class MusicWindowRow(Base):
    """A stretch of a track that was cut for a video, and so is retired: it is never used
    again. `failed` ones failed their mix's QA and are never used either."""

    __tablename__ = "music_windows"
    __table_args__ = (
        CheckConstraint("state IN ('used', 'failed')", name="state"),
        UniqueConstraint("track_id", "start_s"),
        Index(None, "persona_id", "created_at"),
        Index(
            "uq_music_windows_used_for",
            "persona_id",
            "used_for",
            unique=True,
            postgresql_where=text("state = 'used'"),
        ),
        {"schema": AGENT_SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    track_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{AGENT_SCHEMA}.music_tracks.id", ondelete="CASCADE")
    )
    persona_id: Mapped[UUID] = persona_id_column()
    start_s: Mapped[Decimal] = mapped_column(Numeric(8, 3))
    length_s: Mapped[Decimal] = mapped_column(Numeric(8, 3))
    state: Mapped[str] = mapped_column(String(8))
    used_for: Mapped[str | None] = mapped_column(Text)
    """The run that used it (a run key), so that a retried run gets its own mix again."""
    mixed_uri: Mapped[str | None] = mapped_column(Text)
    master_uri: Mapped[str | None] = mapped_column(Text)
    """The video without music, kept (ADR 0046): a remake of the mix never pays for it again."""
    created_at: Mapped[datetime] = created_at_column()


class MusicBankRow(Base):
    """A real track of the owner's bank (ADR 0057), imported by `python -m genai_social.music
    import`: private storage only, never served on its own. The folder it came from is its mood
    and its file name is kept as `source_name`."""

    __tablename__ = "music_bank"
    __table_args__ = (
        Index(None, "mood"),
        {"schema": AGENT_SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    mood: Mapped[str] = mapped_column(String(16))
    source_name: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    """Of the source file: importing it again changes nothing."""
    media_uri: Mapped[str] = mapped_column(Text)
    seconds: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    bpm: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    phase_s: Mapped[Decimal] = mapped_column(Numeric(7, 3))
    lufs: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    true_peak_db: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    bar_db: Mapped[list[float]] = mapped_column(JSONB)
    strong: Mapped[list[list[float]]] = mapped_column(JSONB)
    """Strong sections as [start_s, end_s]: after the intro, bars at the track's usual level or above."""
    starts: Mapped[list[float]] = mapped_column(JSONB)
    """Best starts, in seconds: a strong bar right after quieter ones."""
    energy: Mapped[str | None] = mapped_column(String(8))
    """calm, medium or high: measured at import from the tempo and the strong sections' level,
    or the owner's override. NULL for a track imported before (measured when it is read)."""
    created_at: Mapped[datetime] = created_at_column()


class MusicBankUseRow(Base):
    """A video (or an intro) that used a bank track: what the choice looks back on."""

    __tablename__ = "music_bank_uses"
    __table_args__ = (
        UniqueConstraint("persona_id", "used_for"),
        Index(None, "persona_id", "created_at"),
        Index(None, "created_at"),
        {"schema": AGENT_SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    track_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{AGENT_SCHEMA}.music_bank.id", ondelete="CASCADE")
    )
    persona_id: Mapped[UUID] = mapped_column()
    """No foreign key: a purged genial's rows don't have to go with it for the choice to work."""
    used_for: Mapped[str] = mapped_column(Text)
    """The run (a run key): a retried run gets the same track and the same mix again."""
    start_s: Mapped[Decimal] = mapped_column(Numeric(8, 3))
    mixed_uri: Mapped[str | None] = mapped_column(Text)
    master_uri: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class VideoEncodeRow(Base):
    """A video encoded once for phones (ADR 0057): the original stays in the private bucket, the
    encoded file is the one that is published. Keyed by the original, so a retried run gets its
    encoded file again and the re-encode command never does one twice."""

    __tablename__ = "video_encodes"
    __table_args__ = ({"schema": AGENT_SCHEMA},)

    original_uri: Mapped[str] = mapped_column(Text, primary_key=True)
    encoded_uri: Mapped[str] = mapped_column(Text, unique=True)
    bytes_before: Mapped[int] = mapped_column(BigInteger)
    bytes_after: Mapped[int] = mapped_column(BigInteger)
    ssim: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    created_at: Mapped[datetime] = created_at_column()


class VoiceApprovalRow(Base):
    """The owner's approvals to create a persona's voice (a paid call), kept as a log.
    One approval pays for one voice job."""

    __tablename__ = "voice_approvals"
    __table_args__ = (
        CheckConstraint("approved_by <> ''", name="approved_by"),
        # At most one unused approval for the same voice.
        Index(
            "uq_voice_approvals_unused",
            "persona_id",
            "provider",
            "clip_sha256",
            unique=True,
            postgresql_where=text("call_id IS NULL"),
        ),
        {"schema": AGENT_SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    persona_id: Mapped[UUID] = persona_id_column()
    provider: Mapped[str] = mapped_column(Text)
    clip_sha256: Mapped[str] = mapped_column(String(64))
    approved_by: Mapped[str] = mapped_column(Text)
    approved_at: Mapped[datetime] = created_at_column()
    call_id: Mapped[UUID | None]
    """The voice job that used it (agent.media_jobs and the cost ledger)."""


class MediaVoiceRow(Base):
    """A provider's id for a voice made from one of our clips. Only a cache: deleting a
    row makes the voice again (paid) the next time it's needed."""

    __tablename__ = "media_voices"
    __table_args__ = ({"schema": AGENT_SCHEMA},)

    provider: Mapped[str] = mapped_column(Text, primary_key=True)
    clip_sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    voice_id: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


# --- Layered memory (ADR 0019) ---

EMPTY_ARRAY = text("'{}'")
"""A module constant: inside these classes, `text` is a column."""


class CanonFactRow(Base):
    """A fact that must never be contradicted. Edits keep their versions in
    memory_history; a deletion by the admin removes the row."""

    __tablename__ = "canon_facts"
    __table_args__ = (
        Index(None, "persona_id", "identity"),
        _hnsw("canon_facts", "embedding"),
        {"schema": AGENT_SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    persona_id: Mapped[UUID] = persona_id_column()
    kind: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    identity: Mapped[bool] = mapped_column(Boolean, server_default=false())
    entities: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=EMPTY_ARRAY)
    source_post_id: Mapped[UUID | None]
    embedding: Mapped[Any | None] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    """Null when a daily budget stopped the embedding call."""
    version: Mapped[int]
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class MemoryEventRow(Base):
    """What happened. Raw for a week, then covered by summaries (`archived`)."""

    __tablename__ = "memory_events"
    __table_args__ = (
        UniqueConstraint("persona_id", "key"),
        Index(None, "persona_id", "at"),
        _hnsw("memory_events", "embedding"),
        {"schema": AGENT_SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    persona_id: Mapped[UUID] = persona_id_column()
    kind: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    refs: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid), server_default=EMPTY_ARRAY)
    key: Mapped[str | None] = mapped_column(Text)
    """Makes a write idempotent. Nulls never conflict."""
    embedding: Mapped[Any | None] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    archived: Mapped[bool] = mapped_column(Boolean, server_default=false())
    deleted: Mapped[bool] = mapped_column(Boolean, server_default=false())
    """A tombstone: the words, refs and embedding are gone, the `key` stays so that a
    late retry of the write is recognised and skipped. Never read as memory."""


class DaySummaryRow(Base):
    __tablename__ = "day_summaries"
    __table_args__ = ({"schema": AGENT_SCHEMA},)

    persona_id: Mapped[UUID] = persona_id_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    sources: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid), server_default=EMPTY_ARRAY)
    comment_ids: Mapped[list[UUID]] = mapped_column(
        ARRAY(Uuid), server_default=EMPTY_ARRAY
    )
    stale: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = created_at_column()


class ChapterSummaryRow(Base):
    __tablename__ = "chapter_summaries"
    __table_args__ = (
        _hnsw("chapter_summaries", "embedding"),
        {"schema": AGENT_SCHEMA},
    )

    persona_id: Mapped[UUID] = persona_id_column(primary_key=True)
    week_start: Mapped[date] = mapped_column(Date, primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    sources: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid), server_default=EMPTY_ARRAY)
    comment_ids: Mapped[list[UUID]] = mapped_column(
        ARRAY(Uuid), server_default=EMPTY_ARRAY
    )
    stale: Mapped[bool] = mapped_column(Boolean, server_default=false())
    embedding: Mapped[Any | None] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    created_at: Mapped[datetime] = created_at_column()


class AudienceSignalRow(Base):
    __tablename__ = "audience_signals"
    __table_args__ = (Index(None, "persona_id", "day"), {"schema": AGENT_SCHEMA})

    id: Mapped[UUID] = mapped_column(primary_key=True)
    persona_id: Mapped[UUID] = persona_id_column()
    day: Mapped[date] = mapped_column(Date)
    theme: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    comment_ids: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid))
    sources: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid), server_default=EMPTY_ARRAY)
    created_at: Mapped[datetime] = created_at_column()


class StoryStateRow(Base):
    """Every version of a persona's story state is kept."""

    __tablename__ = "story_states"
    __table_args__ = (
        UniqueConstraint("persona_id", "version"),
        {"schema": AGENT_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    persona_id: Mapped[UUID] = persona_id_column()
    version: Mapped[int]
    state: Mapped[dict[str, Any]] = mapped_column(JSONB)
    by: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    sources: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid), server_default=EMPTY_ARRAY)
    stale: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = created_at_column()


class RelationshipRow(Base):
    """A regular human, a side character or another agent, unique per kind and key
    (whatever its case)."""

    __tablename__ = "relationships"
    __table_args__ = (
        CheckConstraint("kind IN ('human', 'side_character', 'agent')", name="kind"),
        UniqueConstraint("persona_id", "kind", "key_lower"),
        {"schema": AGENT_SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    persona_id: Mapped[UUID] = persona_id_column()
    kind: Mapped[str] = mapped_column(Text)
    key: Mapped[str] = mapped_column(Text)
    key_lower: Mapped[str] = mapped_column(Text)
    """`key` in lower case: what makes a key unique and searchable whatever its case."""
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    """The rest of NewRelationship."""
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class MemoryHistoryRow(Base):
    """Every version of a canon fact, event, relationship or signal. A deletion
    erases `data` from all of an item's rows."""

    __tablename__ = "memory_history"
    __table_args__ = (
        Index(None, "persona_id", "entity_type", "entity_id", "version"),
        {"schema": AGENT_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    persona_id: Mapped[UUID] = persona_id_column()
    entity_type: Mapped[str] = mapped_column(Text)
    entity_id: Mapped[UUID]
    version: Mapped[int]
    change: Mapped[str] = mapped_column(Text)
    data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    by: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = created_at_column()


class DecisionTraceRow(Base):
    """One record per step of an agent, and per admin action."""

    __tablename__ = "decision_trace"
    __table_args__ = (
        Index(None, "persona_id", "at"),
        Index(None, "persona_id", "step", "at"),
        {"schema": AGENT_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    persona_id: Mapped[UUID] = persona_id_column()
    run_id: Mapped[str | None] = mapped_column(Text)
    step: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    inputs: Mapped[dict[str, Any]] = mapped_column(JSONB)
    output: Mapped[dict[str, Any]] = mapped_column(JSONB)
    reasoning: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(16, 10))
    actor: Mapped[str | None] = mapped_column(Text)


class VideoDayRow(Base):
    """A persona's video day (ADR 0028). The caps (two a day in all, two days a week
    each) are checked under a lock by db/video_days.py."""

    __tablename__ = "video_days"
    __table_args__ = ({"schema": AGENT_SCHEMA},)

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    persona_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{AGENT_SCHEMA}.personas.id", ondelete="CASCADE"), primary_key=True
    )


class PostStopRow(Base):
    """A genial whose posts are stopped after several dropped in a row (db/post_stops.py).
    Its replies and story go on; `genai_social.posting resume` lets it post again."""

    __tablename__ = "post_stops"
    __table_args__ = ({"schema": AGENT_SCHEMA},)

    persona_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{AGENT_SCHEMA}.personas.id", ondelete="CASCADE"), primary_key=True
    )
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """Dropped runs before this don't count again."""


class AlertSentRow(Base):
    """An alert that was sent (or deliberately not, the first time: the baseline), so that each
    failure is told once (docs/decisions/0049). The key says what it was about: `job:<call id>`,
    `stuck:<call id>`, `spawn:<id>`, `intro:<id>`, `run:<run id>`, `posts:<persona>:<when>`,
    `digest:<date>`, `baseline`."""

    __tablename__ = "alerts_sent"
    __table_args__ = ({"schema": AGENT_SCHEMA},)

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))
    sent_at: Mapped[datetime] = created_at_column()


class PostRunReasonRow(Base):
    """Why one post run was dropped by the pipeline or failed, with the error. A rejection has
    its reason on the post. One row a run (its Temporal run id, as in `cost_events.run_id`). Written by the post workflow, read by the admin's Engine page
    (ADR 0061); a run from before this table has an outcome in the cost events and no reason."""

    __tablename__ = "post_run_reasons"
    __table_args__ = (
        CheckConstraint("outcome IN ('dropped', 'failed')", name="outcome"),
        Index(None, "persona_id", "created_at"),
        {"schema": AGENT_SCHEMA},
    )

    run_id: Mapped[str] = mapped_column(Text, primary_key=True)
    persona_id: Mapped[UUID] = persona_id_column()
    outcome: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(Text)
    """Short text for people: what the pipeline, the review or the error said."""
    created_at: Mapped[datetime] = created_at_column()
