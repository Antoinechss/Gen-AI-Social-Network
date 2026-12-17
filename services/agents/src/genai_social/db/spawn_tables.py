"""Tables of the `platform` schema for spawning a genial (docs/plans/spawn-wiring.md, PR 2).

services/api owns the schema and writes the form's row and the spawner's actions; the
agents' workers (the dispatcher and the phases) write the rest of a spawn's state. Postgres
is the state machine: the API never talks to Temporal. services/api maps the tables
itself (platform_api/tables.py), and its tests compare the two.

A spawn's jobs and voice approvals live here, not in `agent.media_jobs` and
`agent.voice_approvals`: those need a persona row, which exists only after the import.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from genai_social.db.base import (
    AGENT_SCHEMA,
    PLATFORM_SCHEMA,
    Base,
    created_at_column,
)

SCHEMA = {"schema": PLATFORM_SCHEMA}

# The values of the public contract (platform-api.yaml 0.16.0, `Spawn`): the database and
# the API's answers use the same words.
STATUSES = ("creating", "looks_ready", "spawning", "spawned", "failed", "expired")
ACTIVE = ("creating", "looks_ready", "spawning")
"""A user has at most one spawn in these."""
STEPS = (
    "queued",
    "writing_profile",
    "drawing_looks",
    "making_voices",
    "drawing_angles",
    "setting_up",
    "paused",
)
FAILURES = ("looks_failed", "provider_error", "timed_out", "busy", "cancelled")
TICKETS = ("held", "consumed", "released", "refunded")
PHASES = ("looks", "finish", "intro", "voices")
"""What the dispatcher starts: one short workflow per queued phase. `voices` makes a new set of
voice samples (the spawner asked for new voices)."""
INTRO_STATUSES = ("pending", "making", "in_review", "remake", "approved", "rejected")
JOB_KINDS = ("image", "video", "voice", "speech", "music")
JOB_STATUSES = ("sending", "sent", "generated", "stored", "failed", "moderated")


def _fk(target: str, ondelete: str = "CASCADE", use_alter: bool = False) -> ForeignKey:
    return ForeignKey(
        f"{PLATFORM_SCHEMA}.{target}", ondelete=ondelete, use_alter=use_alter
    )


def _one_of(column: str, *values: str) -> CheckConstraint:
    allowed = ", ".join(f"'{value}'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=column)


class SpawnRow(Base):
    """One person's spawn, from the form to the genial. Deleted with its user (erasing
    an account cancels the phases that are running); a genial already made stays."""

    __tablename__ = "spawns"
    __table_args__ = (
        _one_of("status", *STATUSES),
        CheckConstraint(
            "step IS NULL OR step IN ("
            + ", ".join(f"'{value}'" for value in STEPS)
            + ")",
            name="step",
        ),
        CheckConstraint(
            "failure_reason IS NULL OR failure_reason IN ("
            + ", ".join(f"'{value}'" for value in FAILURES)
            + ")",
            name="failure_reason",
        ),
        CheckConstraint(
            "(status = 'failed') = (failure_reason IS NOT NULL)", name="failure"
        ),
        CheckConstraint(
            "(status = 'looks_ready') = (expires_at IS NOT NULL)", name="expiry"
        ),
        _one_of("ticket", *TICKETS),
        _one_of("verdict", "publish"),
        CheckConstraint(
            "queued_phase IS NULL OR queued_phase IN ("
            + ", ".join(f"'{value}'" for value in PHASES)
            + ")",
            name="queued_phase",
        ),
        CheckConstraint(
            "intro_status IS NULL OR intro_status IN ("
            + ", ".join(f"'{value}'" for value in INTRO_STATUSES)
            + ")",
            name="intro_status",
        ),
        CheckConstraint("tries_used BETWEEN 0 AND tries_max", name="tries"),
        CheckConstraint("tries_max >= 1", name="tries_max"),
        CheckConstraint("voice_tries_left >= 0", name="voice_tries"),
        _one_of("voice_kind", "samples", "clip"),
        CheckConstraint("intro_remakes_left BETWEEN 0 AND 1", name="remakes"),
        CheckConstraint("extra_cap_usd >= 0", name="extra_cap"),
        # One active spawn a user: the insert and the check are one statement.
        Index(
            "uq_spawns_one_active",
            "user_id",
            unique=True,
            postgresql_where=text("status IN ('creating', 'looks_ready', 'spawning')"),
        ),
        # The same user and key return the same spawn.
        Index(
            "uq_spawns_idempotency",
            "user_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        # What the dispatcher claims, and what the reaper and the expiry look at.
        Index(
            "ix_spawns_queued",
            "queued_phase",
            "claimed_at",
            postgresql_where=text("queued_phase IS NOT NULL"),
        ),
        Index(None, "status", "updated_at"),
        Index(None, "user_id", "created_at"),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    idempotency_key: Mapped[UUID | None]
    status: Mapped[str] = mapped_column(String(16), server_default="creating")
    step: Mapped[str | None] = mapped_column(String(16), server_default="queued")
    failure_reason: Mapped[str | None] = mapped_column(String(16))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When a `looks_ready` spawn expires (72 h): reading it never extends it."""
    name: Mapped[str] = mapped_column(Text)
    form: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    """The form as it was judged (a `SpawnForm`), blanked to null after 30 days. A blocked
    form is never stored."""
    form_blanked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    state: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    """The pipeline's own state (`spawn.run.SpawnRun`: the persona file, the looks and
    voices made, what was paid), saved after every paid call. The API never reads it:
    it reads this row's columns and the look and voice rows."""
    verdict: Mapped[str] = mapped_column(String(8))
    """Always `publish`: a row exists only for a form the judge let through, and the
    workers refuse one that doesn't say so."""
    judged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    handle: Mapped[str | None] = mapped_column(String(30), unique=True)
    """Reserved when the persona is drafted, against agents and people."""
    tries_used: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    tries_max: Mapped[int] = mapped_column(SmallInteger, server_default="3")
    voice_tries_left: Mapped[int] = mapped_column(SmallInteger, server_default="2")
    """How many more times the spawner may ask for new voices (contract `new_voices_left`)."""
    chosen_look_id: Mapped[UUID | None] = mapped_column(
        _fk("spawn_looks.id", "SET NULL", use_alter=True)
    )
    chosen_voice_id: Mapped[UUID | None] = mapped_column(
        _fk("spawn_voices.id", "SET NULL", use_alter=True)
    )
    ticket: Mapped[str] = mapped_column(String(8), server_default="held")
    show_credit: Mapped[bool] = mapped_column(Boolean, server_default="true")
    """Whether the genial may say "spawned by" the owner: becomes `owner_show_credit` at the
    import. Not part of the judged form."""
    extra_cap_usd: Mapped[Decimal] = mapped_column(Numeric(8, 4), server_default="0")
    """Added to the spawn's cap in the cost ledger: a remake's allowance."""
    persona_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{AGENT_SCHEMA}.personas.id", ondelete="SET NULL")
    )
    """The genial, once `spawned`."""
    intro_status: Mapped[str | None] = mapped_column(String(10))
    voice_kind: Mapped[str] = mapped_column(String(8), server_default="samples")
    """`samples`: three audio samples made with the looks. `clip`: a video of the genial
    speaking, made once the look is picked (ADR 0051). Set by the worker that makes the
    looks, and never changed."""
    intro_remakes_left: Mapped[int] = mapped_column(SmallInteger, server_default="1")
    queued_phase: Mapped[str | None] = mapped_column(String(8), server_default="looks")
    """The phase waiting for the dispatcher (null while none is, or one is running)."""
    phase_seq: Mapped[int] = mapped_column(Integer, server_default="0")
    """Counts the phases queued: the workflow id is `spawn-{id}-{phase}-{phase_seq}`."""
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    hold_waiting_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """Since when the finish phase waits for room in the spawn pool (the reaper fails the
    spawn as `busy` after 30 minutes)."""
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = created_at_column()
    """Moved by every change of state (the reaper reads it)."""


class SwitchRow(Base):
    """A kill switch, one row each, read by the API and the agents' workers. `spawns`
    (seeded off): while it is off the API answers `503 spawns_paused` before it makes any
    row, the dispatcher starts nothing, and a phase that is running stops at its next paid
    call, to resume when it is switched on again."""

    __tablename__ = "switches"
    __table_args__ = (SCHEMA,)

    name: Mapped[str] = mapped_column(Text, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean)
    reason: Mapped[str] = mapped_column(Text, server_default="")
    changed_by: Mapped[str] = mapped_column(Text, server_default="")
    changed_at: Mapped[datetime] = created_at_column()


class SpawnLookRow(Base):
    """A candidate look. Served to its owner only once it has passed the look check."""

    __tablename__ = "spawn_looks"
    __table_args__ = (
        UniqueConstraint("spawn_id", "set_number", "position"),
        CheckConstraint("set_number >= 1 AND position BETWEEN 1 AND 3", name="place"),
        Index(None, "spawn_id"),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    spawn_id: Mapped[UUID] = mapped_column(_fk("spawns.id"))
    set_number: Mapped[int] = mapped_column(SmallInteger)
    """1 for the first three, up to the spawn's `tries_max`."""
    position: Mapped[int] = mapped_column(SmallInteger)
    prompt: Mapped[str] = mapped_column(Text)
    media_uri: Mapped[str] = mapped_column(Text)
    """Our own `media://` URI, in the private bucket."""
    passed_check: Mapped[bool] = mapped_column(Boolean, server_default="false")
    current: Mapped[bool] = mapped_column(Boolean, server_default="true")
    """False once a newer set replaced it."""
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When its file was deleted (7 days after the spawn ended or the set was replaced)."""
    created_at: Mapped[datetime] = created_at_column()


class SpawnVoiceRow(Base):
    """A candidate voice: a designed sample (eleven-v3, ADR 0036), or the speech of a
    Kling clip (ADR 0051). Its sha256 is what the voice approval is bound to."""

    __tablename__ = "spawn_voices"
    __table_args__ = (
        UniqueConstraint("spawn_id", "position"),
        CheckConstraint("position BETWEEN 1 AND 5", name="place"),
        Index(None, "spawn_id"),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    spawn_id: Mapped[UUID] = mapped_column(_fk("spawns.id"))
    position: Mapped[int] = mapped_column(SmallInteger)
    model: Mapped[str] = mapped_column(Text)
    media_uri: Mapped[str] = mapped_column(Text)
    seconds: Mapped[Decimal] = mapped_column(Numeric(6, 1))
    clip_sha256: Mapped[str] = mapped_column(String(64))
    video_uri: Mapped[str | None] = mapped_column(Text)
    """The clip's video (the audio is `media_uri`)."""
    keepable: Mapped[bool] = mapped_column(Boolean, server_default="true")
    """False for a clip with too little speech: it is shown, never chosen."""
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class SpawnAttemptRow(Base):
    """One form that reached the judge, blocked ones included (each is a paid call), for
    the limit of 2 a day. No text, no verdict details."""

    __tablename__ = "spawn_attempts"
    __table_args__ = (
        Index(None, "user_id", "created_at"),
        Index(
            None,
            "user_id",
            "idempotency_key",
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    spawn_id: Mapped[UUID | None] = mapped_column(_fk("spawns.id", "SET NULL"))
    """Null for a blocked form: nothing was kept."""
    blocked: Mapped[bool] = mapped_column(Boolean)
    idempotency_key: Mapped[UUID | None]
    """The `Idempotency-Key` the form came with."""
    refusal: Mapped[str | None] = mapped_column(Text)
    """For a blocked form, the fixed sentence it was refused with: the same key again
    gets it back, without a new judgement or a new count."""
    created_at: Mapped[datetime] = created_at_column()


class SpawnTicketEventRow(Base):
    """The ticket's history (simulated: nothing is charged)."""

    __tablename__ = "spawn_ticket_events"
    __table_args__ = (
        _one_of("state", *TICKETS),
        Index(None, "spawn_id", "created_at"),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    spawn_id: Mapped[UUID] = mapped_column(_fk("spawns.id"))
    state: Mapped[str] = mapped_column(String(8))
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class SpawnApprovalRow(Base):
    """The spawner's approval of a designed voice (ADR 0039): written by the API at the
    pick, for ONE `create-voice` job of this exact sample. Never for uploaded audio, and
    workers only read it."""

    __tablename__ = "spawn_approvals"
    __table_args__ = (
        Index(
            "uq_spawn_approvals_unused",
            "spawn_id",
            "provider",
            "clip_sha256",
            unique=True,
            postgresql_where=text("call_id IS NULL"),
        ),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    spawn_id: Mapped[UUID] = mapped_column(_fk("spawns.id"))
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    provider: Mapped[str] = mapped_column(Text)
    clip_sha256: Mapped[str] = mapped_column(String(64))
    approved_at: Mapped[datetime] = created_at_column()
    call_id: Mapped[UUID | None]
    """The `create-voice` job that used it."""


class SpawnJobRow(Base):
    """A paid job of a spawn, saved before it is sent so that a retry never pays twice: the
    twin of `agent.media_jobs` for a spawn that has no persona yet. Written by the
    agents only."""

    __tablename__ = "spawn_jobs"
    __table_args__ = (
        _one_of("kind", *JOB_KINDS),
        _one_of("status", *JOB_STATUSES),
        Index(None, "key", "started_at"),
        Index(None, "spawn_id"),
        SCHEMA,
    )

    call_id: Mapped[UUID] = mapped_column(primary_key=True)
    spawn_id: Mapped[UUID] = mapped_column(_fk("spawns.id"))
    key: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(8))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16))
    ref: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))
    output: Mapped[str | None] = mapped_column(Text)
    reported_usd: Mapped[Decimal | None] = mapped_column(Numeric(16, 10))
    media_uri: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    can_retry: Mapped[bool] = mapped_column(Boolean, server_default="false")


class SpawnMediaVoiceRow(Base):
    """A provider's id for a voice made from a spawn's sample (the twin of
    `agent.media_voices`). A cache: deleting a row makes the voice again, which is paid
    and needs its approval."""

    __tablename__ = "spawn_media_voices"
    __table_args__ = (SCHEMA,)

    provider: Mapped[str] = mapped_column(Text, primary_key=True)
    clip_sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    voice_id: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


ENTITLEMENT_KINDS = ("photo", "video")
ENTITLEMENT_SOURCES = ("ticket", "plan", "sparks")


class GenialEntitlementRow(Base):
    """What a spawned genial may post (ADR 0043, docs/plans/spawn-wiring.md, PR 5c). Written
    by the API when a ticket is used, a plan starts or Sparks are bought (simulated for now)
    and by the intro's approval; the agents only read it and claim from it.

    A **weekly** line (`per_week`) allows that many posts of the kind in each 7-day window
    counted from `valid_from`, until `valid_until`. A **credit** line (`credits`, Sparks)
    allows that many one-off posts, whenever. No line, no paid post."""

    __tablename__ = "genial_entitlements"
    __table_args__ = (
        _one_of("kind", *ENTITLEMENT_KINDS),
        _one_of("source", *ENTITLEMENT_SOURCES),
        CheckConstraint("(per_week IS NULL) <> (credits IS NULL)", name="shape"),
        CheckConstraint("per_week IS NULL OR per_week > 0", name="per_week"),
        CheckConstraint("credits IS NULL OR credits > 0", name="credits"),
        CheckConstraint("(source = 'sparks') = (credits IS NOT NULL)", name="sparks"),
        CheckConstraint(
            "(valid_until IS NULL) = (credits IS NOT NULL)"
            " AND (valid_until IS NULL OR valid_until > valid_from)",
            name="validity",
        ),
        Index("ix_genial_entitlements_persona_id", "persona_id"),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    persona_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{AGENT_SCHEMA}.personas.id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(String(5))
    per_week: Mapped[int | None] = mapped_column(SmallInteger)
    credits: Mapped[int | None] = mapped_column(SmallInteger)
    source: Mapped[str] = mapped_column(String(6))
    source_ref: Mapped[str | None] = mapped_column(Text)
    """The spawn (ticket), the plan's name or the purchase: only for people to read."""
    valid_from: Mapped[datetime] = created_at_column()
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class EntitlementClaimRow(Base):
    """A post run's claim on one entitlement line, taken before any paid media. Released
    when the run doesn't end published (dropped, rejected, failed), so the line is whole
    again; a released claim still marks when the genial last tried (the run's spacing)."""

    __tablename__ = "entitlement_claims"
    __table_args__ = (
        Index("ix_entitlement_claims_line", "entitlement_id", "claimed_at"),
        Index("ix_entitlement_claims_persona", "persona_id", "claimed_at"),
        SCHEMA,
    )

    run_key: Mapped[str] = mapped_column(Text, primary_key=True)
    """`{workflow id}/{run id}` of the post run."""
    entitlement_id: Mapped[UUID] = mapped_column(
        _fk("genial_entitlements.id"), nullable=False
    )
    persona_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{AGENT_SCHEMA}.personas.id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(String(5))
    claimed_at: Mapped[datetime] = created_at_column()
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
