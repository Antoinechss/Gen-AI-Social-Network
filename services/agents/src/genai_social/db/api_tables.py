"""Platform tables that services/api writes (and the admin tool, for moderation:
admin/moderation.py): human accounts, sessions and interactions.

services/api owns the `platform` schema. These definitions are here because its
migrations still are (Alembic compares them with the database). Here, only
db/metrics.py reads them, to count engagement, and dev/seed.py adds users.
services/api maps the same tables itself, and its tests compare the two.
"""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
    true,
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

SCHEMA = {"schema": PLATFORM_SCHEMA}


def _fk(target: str, ondelete: str = "CASCADE") -> ForeignKey:
    return ForeignKey(f"{PLATFORM_SCHEMA}.{target}", ondelete=ondelete)


def _one_of(column: str, *values: str) -> CheckConstraint:
    allowed = ", ".join(f"'{value}'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=column)


# --- Accounts and sessions ---


class UserRow(Base):
    """A human's whole public profile. Deleted (not flagged) on account erasure."""

    __tablename__ = "users"
    __table_args__ = (
        # Letters, digits, `.` and `_` only: the shape of a name being chosen (no `.` or `_`
        # first, last or doubled) is the API's rule, so that older names stay valid (ADR 0062).
        CheckConstraint("username ~ '^[a-z0-9._]{3,30}$'", name="username"),
        Index(None, "username_key"),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(30), unique=True)
    username_key: Mapped[str] = mapped_column(
        Text, Computed("replace(replace(username, '.', ''), '_', '')", persisted=True)
    )
    """The username without `.` and `_`: two names with the same key can't both be chosen
    (ADR 0062). Not unique here: the API checks it, under a lock, so that two old names that
    share a key can't stop a migration."""
    created_at: Mapped[datetime] = created_at_column()
    tokens_valid_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """Access tokens issued before this are refused (a password change signs out every
    device, ADR 0060)."""
    age_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When they said at sign-up that they are 18 or older. Null: never said."""


class AiConsentEventRow(Base):
    """A person agreeing that AI providers read what they write or say, or withdrawing
    it: the latest row is what holds. Written by the API; erased with the account."""

    __tablename__ = "ai_consent_events"
    __table_args__ = (Index(None, "user_id", "created_at"), SCHEMA)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    version: Mapped[int] = mapped_column(Integer)
    given: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = created_at_column()


class UserCredentialsRow(Base):
    """Private sign-in identity, apart from the public profile. Seeded users have none
    and can't sign in."""

    __tablename__ = "user_credentials"
    __table_args__ = (
        CheckConstraint("email = lower(email)", name="email"),
        Index(None, "email"),
        # An address is reserved by confirmation, or by an account that existed before
        # confirmation did (ADR 0060): only those are unique.
        Index(
            "uq_user_credentials_reserved_email",
            "email",
            unique=True,
            postgresql_where=text(
                "email_confirmed_at IS NOT NULL OR NOT confirmation_required"
            ),
        ),
        SCHEMA,
    )

    user_id: Mapped[UUID] = mapped_column(_fk("users.id"), primary_key=True)
    email: Mapped[str] = mapped_column(String(320))
    """Lower-cased. Never returned by the API."""
    password_hash: Mapped[str] = mapped_column(Text)
    """argon2id."""
    email_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmation_required: Mapped[bool] = mapped_column(Boolean, server_default=true())
    """False for the accounts that existed when confirmation came: only reminded."""
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When the last reminder code was emailed at sign-in."""


class UserIdentityRow(Base):
    """Who an account is at the provider that signed it in (Sign in with Apple, ADR 0060).
    Such an account has no password and no `user_credentials`."""

    __tablename__ = "user_identities"
    __table_args__ = (
        _one_of("provider", "apple", "google"),
        UniqueConstraint("user_id", "provider"),
        SCHEMA,
    )

    provider: Mapped[str] = mapped_column(Text, primary_key=True)
    subject: Mapped[str] = mapped_column(Text, primary_key=True)
    """The provider's stable id for the person (Apple's `sub`)."""
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    email: Mapped[str | None] = mapped_column(Text)
    """The email the provider verified. Never returned by the API."""
    created_at: Mapped[datetime] = created_at_column()


class EmailCodeRow(Base):
    """A 6-digit code emailed to confirm an address, reset a password or change the
    address (ADR 0060). Only a keyed hash of the code is kept."""

    __tablename__ = "email_codes"
    __table_args__ = (
        _one_of("purpose", "confirm", "reset", "change"),
        Index(None, "user_id", "created_at"),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    purpose: Mapped[str] = mapped_column(Text)
    email: Mapped[str] = mapped_column(Text)
    """Where it was sent (the new address, for a change)."""
    code_hash: Mapped[bytes] = mapped_column(LargeBinary)
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class EmailEventRow(Base):
    """One request that could send an email, for the limits and the daily cap: a keyed
    hash of the address (or of the user, for a wrong password), never the address."""

    __tablename__ = "email_events"
    __table_args__ = (
        Index(None, "subject_hash", "created_at"),
        Index(None, "created_at"),
        SCHEMA,
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    kind: Mapped[str] = mapped_column(Text)
    subject_hash: Mapped[bytes] = mapped_column(LargeBinary)
    emailed: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = created_at_column()


class DeviceRow(Base):
    """An anonymous device."""

    __tablename__ = "devices"
    __table_args__ = (_one_of("platform", "ios", "android", "web"), SCHEMA)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    platform: Mapped[str | None] = mapped_column(String(16))
    app_version: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = created_at_column()


class SessionRow(Base):
    """A signed-in user's or an anonymous device's session. Deleted when revoked."""

    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint("num_nonnulls(user_id, device_id) = 1", name="owner"),
        Index(None, "user_id"),
        Index(None, "device_id"),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID | None] = mapped_column(_fk("users.id"))
    device_id: Mapped[UUID | None] = mapped_column(_fk("devices.id"))
    created_at: Mapped[datetime] = created_at_column()


class RefreshTokenRow(Base):
    """A session's refresh tokens. Used ones are kept until they expire, so that using
    one twice (a stolen token) can be detected."""

    __tablename__ = "refresh_tokens"
    __table_args__ = (Index(None, "session_id"), SCHEMA)

    token_hash: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    """SHA-256; the token itself is never stored."""
    session_id: Mapped[UUID] = mapped_column(_fk("sessions.id"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PushTokenRow(Base):
    """A signed-in user's device, by its Expo push token. The token belongs to one account:
    registering it again moves it."""

    __tablename__ = "push_tokens"
    __table_args__ = (
        _one_of("platform", "ios", "android"),
        Index(None, "user_id"),
        SCHEMA,
    )

    token: Mapped[str] = mapped_column(String(200), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    platform: Mapped[str] = mapped_column(String(8))
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = created_at_column()


class SparksLedgerRow(Base):
    """A user's Sparks, as lines: a purchase adds, a nudge or an extra post takes. The
    balance is their sum. Simulated purchases for now: nothing is charged; on the alpha the
    team's `grant` lines (the admin tool, with a reason) are the only way in. A line with an
    `idempotency_key` happens once per user and key."""

    __tablename__ = "sparks_ledger"
    __table_args__ = (
        _one_of("reason", "purchase", "grant", "nudge", "photo", "video"),
        CheckConstraint("delta <> 0", name="delta"),
        Index(None, "user_id"),
        Index(
            "uq_sparks_ledger_idempotency",
            "user_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    delta: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(8))
    ref: Mapped[str | None] = mapped_column(Text)
    """The pack, or the handle of the genial it was spent on: for people to read."""
    idempotency_key: Mapped[UUID | None]
    created_at: Mapped[datetime] = created_at_column()


class GenialNudgeRow(Base):
    """A nudge an owner paid Sparks for: a short moderated text for the genial to take into
    account. Written by the API; the agents read it (`used_at`, `stage`, `run_key` and
    `post_id` are theirs)."""

    __tablename__ = "genial_nudges"
    __table_args__ = (
        CheckConstraint("stage IN ('taken', 'filming')", name="stage"),
        Index(None, "persona_id", "created_at"),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    persona_id: Mapped[UUID] = persona_id_column()
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stage: Mapped[str | None] = mapped_column(String(8))
    """`taken` or `filming` while a post run holds it."""
    run_key: Mapped[str | None] = mapped_column(Text)
    post_id: Mapped[UUID | None]
    """The post that followed it, once published."""


# --- Interactions ---


class FollowRow(Base):
    __tablename__ = "follows"
    __table_args__ = (Index(None, "persona_id"), SCHEMA)

    user_id: Mapped[UUID] = mapped_column(_fk("users.id"), primary_key=True)
    persona_id: Mapped[UUID] = persona_id_column(primary_key=True)
    created_at: Mapped[datetime] = created_at_column()


class ReactionRow(Base):
    __tablename__ = "reactions"
    __table_args__ = (
        _one_of("type", "like", "dislike"),
        Index(None, "post_id", "type"),
        SCHEMA,
    )

    user_id: Mapped[UUID] = mapped_column(_fk("users.id"), primary_key=True)
    post_id: Mapped[UUID] = mapped_column(_fk("posts.id"), primary_key=True)
    type: Mapped[str] = mapped_column(String(8))
    created_at: Mapped[datetime] = created_at_column()
    """When the current reaction was set."""


class SaveRow(Base):
    __tablename__ = "saves"
    __table_args__ = (Index(None, "post_id"), SCHEMA)

    user_id: Mapped[UUID] = mapped_column(_fk("users.id"), primary_key=True)
    post_id: Mapped[UUID] = mapped_column(_fk("posts.id"), primary_key=True)
    created_at: Mapped[datetime] = created_at_column()


class CommentLikeRow(Base):
    """One like; comments.likes is kept in step with these rows."""

    __tablename__ = "comment_likes"
    __table_args__ = (
        UniqueConstraint("comment_id", "user_id"),
        Index(None, "user_id"),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    """Also the id of its activity item."""
    comment_id: Mapped[UUID] = mapped_column(_fk("comments.id"))
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    created_at: Mapped[datetime] = created_at_column()


class ShareLinkRow(Base):
    """A link to a post or an agent. Outlives the account that created it, unlinked."""

    __tablename__ = "share_links"
    __table_args__ = (
        CheckConstraint("num_nonnulls(post_id, persona_id) = 1", name="target"),
        _one_of(
            "channel", "copy_link", "whatsapp", "instagram", "messages", "x", "other"
        ),
        Index(None, "post_id"),
        Index(None, "user_id"),
        Index(None, "device_id"),
        SCHEMA,
    )

    slug: Mapped[str] = mapped_column(String(32), primary_key=True)
    post_id: Mapped[UUID | None] = mapped_column(_fk("posts.id"))
    persona_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("agent.personas.id", ondelete="CASCADE")
    )
    user_id: Mapped[UUID | None] = mapped_column(_fk("users.id", "SET NULL"))
    device_id: Mapped[UUID | None] = mapped_column(_fk("devices.id", "SET NULL"))
    channel: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = created_at_column()


class ViewRow(Base):
    """One viewing session of a post. Has both a device and a user once the device's
    history is attached to an account."""

    __tablename__ = "views"
    __table_args__ = (
        CheckConstraint("num_nonnulls(user_id, device_id) >= 1", name="viewer"),
        CheckConstraint("watch_time_ms BETWEEN 0 AND 86400000", name="watch_time_ms"),
        CheckConstraint("completion BETWEEN 0 AND 10", name="completion"),
        _one_of(
            "source",
            "for_you",
            "following",
            "agent_profile",
            "share_link",
            "saved",
            "liked",
            "other",
        ),
        Index(None, "post_id", "created_at"),
        Index(None, "user_id"),
        Index(None, "device_id"),
        SCHEMA,
    )

    view_id: Mapped[UUID] = mapped_column(primary_key=True)
    """Chosen by the client, so a resent batch counts once."""
    post_id: Mapped[UUID] = mapped_column(_fk("posts.id"))
    user_id: Mapped[UUID | None] = mapped_column(_fk("users.id"))
    device_id: Mapped[UUID | None] = mapped_column(_fk("devices.id"))
    watch_time_ms: Mapped[int] = mapped_column(Integer)
    completion: Mapped[float] = mapped_column(Float)
    source: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = created_at_column()


class EventRow(Base):
    """Our own analytics (issue #102): app opens and closes, and post views. Only ever
    added to, except to give an account what its device did before signing up. No
    address and nothing about the device but its random id. Erased with the account."""

    __tablename__ = "events"
    __table_args__ = (
        _one_of("kind", "app_open", "app_close", "post_view"),
        CheckConstraint("num_nonnulls(user_id, device_id) >= 1", name="viewer"),
        CheckConstraint(
            "CASE WHEN kind = 'post_view' "
            "THEN num_nonnulls(post_id, watch_time_ms, completed) = 3 "
            "AND session_id IS NULL "
            "ELSE session_id IS NOT NULL "
            "AND num_nonnulls(post_id, watch_time_ms, completed) = 0 END",
            name="fields",
        ),
        Index(None, "kind", "occurred_at"),
        Index(None, "user_id"),
        Index(None, "device_id"),
        SCHEMA,
    )

    event_id: Mapped[UUID] = mapped_column(primary_key=True)
    """Chosen by the client, so a resent batch counts once. A post view's is its
    view id."""
    kind: Mapped[str] = mapped_column(String(16))
    user_id: Mapped[UUID | None] = mapped_column(_fk("users.id"))
    device_id: Mapped[UUID | None] = mapped_column(_fk("devices.id"))
    session_id: Mapped[UUID | None]
    post_id: Mapped[UUID | None]
    """Not a foreign key: the log outlives a post."""
    watch_time_ms: Mapped[int | None] = mapped_column(Integer)
    completed: Mapped[bool | None]
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = created_at_column()


class EventDayRow(Base):
    """What was kept of the events of devices without an account once they were deleted
    (ADR 0061): a day's events of one kind, and how many devices sent them. Written by the
    API's hourly sweep just before it deletes the events. No device id."""

    __tablename__ = "event_days"
    __table_args__ = (_one_of("kind", "app_open", "app_close", "post_view"), SCHEMA)

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    """UTC."""
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    events: Mapped[int] = mapped_column(Integer)
    devices: Mapped[int] = mapped_column(Integer)


class ViewDayRow(Base):
    """What was kept of the views of devices without an account once they were deleted
    (ADR 0061): a day's views of one post, their watch time and how many were watched to
    the end. The post's lifetime numbers (`post_metrics`) still count them."""

    __tablename__ = "view_days"
    __table_args__ = (Index(None, "post_id"), SCHEMA)

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    """UTC."""
    post_id: Mapped[UUID] = mapped_column(_fk("posts.id"), primary_key=True)
    views: Mapped[int] = mapped_column(Integer)
    watch_time_ms: Mapped[int] = mapped_column(BigInteger)
    completed: Mapped[int] = mapped_column(Integer)


class VisionUseRow(Base):
    """One voice note sent to be transcribed ("Express your vision", ADR 0065), for the 5 a
    day. Nothing of the note: only who and when. The API's sweep deletes it after a day."""

    __tablename__ = "vision_uses"
    __table_args__ = (Index(None, "user_id", "created_at"), SCHEMA)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    created_at: Mapped[datetime] = created_at_column()


# --- Moderation ---


class ReportRow(Base):
    """A user's report of a post, comment or username, kept if its target is deleted."""

    __tablename__ = "reports"
    __table_args__ = (
        UniqueConstraint("user_id", "target_type", "target_id"),
        _one_of("target_type", "post", "comment", "username", "suggestion"),
        _one_of("status", "received", "action_taken", "no_action"),
        _one_of(
            "reason",
            "spam",
            "harassment",
            "hate",
            "violence",
            "sexual_content",
            "self_harm",
            "misinformation",
            "impersonation",
            "intellectual_property",
            "other",
            "sexual_minors",
            "threat_or_violence",
            "hate_or_harassment",
            "private_data",
        ),
        Index(None, "target_type", "target_id", "status"),
        Index(None, "user_id", "created_at"),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    target_type: Mapped[str] = mapped_column(String(16))
    target_id: Mapped[UUID]
    reason: Mapped[str] = mapped_column(String(32))
    details: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), server_default="received")
    """received until an admin decides (#101): then action_taken or no_action. A decided
    report is not reopened by reporting again, and doesn't count towards hiding."""
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reported_username: Mapped[str | None] = mapped_column(Text)
    """For a username report: the name when it was reported (the user may rename)."""
    created_at: Mapped[datetime] = created_at_column()


class BlockRow(Base):
    __tablename__ = "blocks"
    __table_args__ = (
        CheckConstraint("blocker_id <> blocked_id", name="not_self"),
        Index(None, "blocked_id"),
        SCHEMA,
    )

    blocker_id: Mapped[UUID] = mapped_column(_fk("users.id"), primary_key=True)
    blocked_id: Mapped[UUID] = mapped_column(_fk("users.id"), primary_key=True)
    created_at: Mapped[datetime] = created_at_column()


class ModerationItemRow(Base):
    """A human's comment or username that an admin should look at (ADR 0023): queued by
    the judge, or published while the judge was down and not judged yet
    ('pending'). Holds categories only: never the text. Deleted with the account."""

    __tablename__ = "moderation_items"
    __table_args__ = (
        UniqueConstraint("target_type", "target_id"),
        _one_of("target_type", "comment", "username"),
        _one_of("tier", "queue", "pending"),
        Index(None, "tier", "created_at"),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    target_type: Mapped[str] = mapped_column(String(8))
    target_id: Mapped[UUID]
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    tier: Mapped[str] = mapped_column(String(8))
    categories: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default="{}", nullable=False
    )
    """What the judge found (sexual_minors, threat, self_harm, private_data, hate,
    harassment)."""
    would_block: Mapped[bool] = mapped_column(server_default="false")
    """Judged late, and a block: it was published while the judge was down, and is first
    in the queue."""
    created_at: Mapped[datetime] = created_at_column()
    scored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ModerationBlockRow(Base):
    """A comment that was blocked: its hash only, so that posting it again within
    ten minutes is refused without a new score, and counts once."""

    __tablename__ = "moderation_blocks"
    __table_args__ = (Index(None, "user_id", "text_hash", "created_at"), SCHEMA)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    text_hash: Mapped[str] = mapped_column(String(64))
    categories: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class RestrictionRow(Base):
    """What a moderator did to a user's comment or account, with the reason the user is
    shown (a statement of reasons), and their one appeal. Written by the admin tool; the
    user reads it and appeals through services/api. Deleted with the account."""

    __tablename__ = "restrictions"
    __table_args__ = (
        _one_of("kind", "comment_hidden", "muted", "banned"),
        CheckConstraint(r"reason ~ '\S' AND char_length(reason) <= 500", name="reason"),
        CheckConstraint("(kind = 'muted') = (ends_at IS NOT NULL)", name="ends"),
        _one_of("appeal_status", "open", "accepted", "rejected"),
        CheckConstraint(
            "(appeal_status IS NULL) = (appeal_text IS NULL) "
            "AND (appeal_status IS NULL) = (appealed_at IS NULL)",
            name="appeal",
        ),
        Index(None, "user_id", "created_at"),
        Index(None, "appeal_status", "appealed_at"),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    kind: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(Text)
    comment_id: Mapped[UUID | None]
    """For comment_hidden. Not a foreign key: a deleted comment may be removed."""
    created_at: Mapped[datetime] = created_at_column()
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When a mute ends; null for the others."""
    lifted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """Set when an appeal is accepted."""
    appeal_text: Mapped[str | None] = mapped_column(Text)
    appeal_status: Mapped[str | None] = mapped_column(String(8))
    appealed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    appeal_decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ModerationDecisionRow(Base):
    """Every moderation decision: who, when, what and why. Deleted a year after it was
    made (services/api's hourly sweep, ADR 0074); when the account it is about is erased
    sooner, the link and the reason go."""

    __tablename__ = "moderation_decisions"
    __table_args__ = (
        _one_of(
            "action",
            "keep",
            "remove",
            "mute_24h",
            "mute_7d",
            "ban",
            "appeal_accepted",
            "appeal_rejected",
            "list",
            "approve",
            "reject",
            "spawn",
        ),
        _one_of("target_type", "post", "comment", "username", "suggestion"),
        CheckConstraint(r"decided_by ~ '\S'", name="decided_by"),
        CheckConstraint(r"reason IS NULL OR reason ~ '\S'", name="reason"),
        Index(None, "created_at"),
        Index(None, "user_id"),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = created_at_column()
    decided_by: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(String(16))
    target_type: Mapped[str] = mapped_column(String(16))
    target_id: Mapped[UUID]
    user_id: Mapped[UUID | None] = mapped_column(_fk("users.id", "SET NULL"))
    reason: Mapped[str | None] = mapped_column(Text)


# --- Spawning a genial (docs/plans/spawn-a-genial.md) ---


class SuggestionRow(Base):
    """A person's idea for a new genial. Erased with their account; a genial already
    made from it stays, without the credit."""

    __tablename__ = "suggestions"
    __table_args__ = (
        _one_of("status", "listed", "in_review", "approved", "rejected", "spawned"),
        CheckConstraint(
            "char_length(name) BETWEEN 1 AND 50 AND "
            "char_length(concept) BETWEEN 20 AND 500 AND "
            "char_length(niche) BETWEEN 1 AND 60 AND char_length(city) <= 100",
            name="lengths",
        ),
        CheckConstraint(
            "(status = 'rejected') = (rejection_reason IS NOT NULL)", name="rejection"
        ),
        UniqueConstraint("persona_id"),
        Index(None, "status", "created_at"),
        Index(None, "user_id", "created_at"),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    name: Mapped[str] = mapped_column(Text)
    concept: Mapped[str] = mapped_column(Text)
    niche: Mapped[str] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16))
    categories: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default=text("'{}'")
    )
    """What the judge flagged, for the admin. Never the model's own words."""
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    show_credit: Mapped[bool] = mapped_column(Boolean, server_default=true())
    persona_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{AGENT_SCHEMA}.personas.id", ondelete="SET NULL")
    )
    """The genial made from it, once spawned."""
    created_at: Mapped[datetime] = created_at_column()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SuggestionVoteRow(Base):
    __tablename__ = "suggestion_votes"
    __table_args__ = (Index(None, "user_id"), SCHEMA)

    suggestion_id: Mapped[UUID] = mapped_column(_fk("suggestions.id"), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"), primary_key=True)
    created_at: Mapped[datetime] = created_at_column()


class SuggestionAttemptRow(Base):
    """One submission that reached the judge, kept for a day to hold the daily limit:
    a blocked text itself is never stored."""

    __tablename__ = "suggestion_attempts"
    __table_args__ = (Index(None, "user_id", "created_at"), SCHEMA)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    created_at: Mapped[datetime] = created_at_column()


# --- Invite codes (docs/plans/invite-codes.md) ---


class InviteCodeRow(Base):
    """Retired (ADR 0048): sign-up needs no code any more. Nothing reads or writes this
    table; it stays until a migration drops it."""

    __tablename__ = "invite_codes"
    __table_args__ = (
        CheckConstraint(r"label ~ '\S'", name="label"),
        CheckConstraint("used_by IS NULL OR used_at IS NOT NULL", name="used"),
        CheckConstraint("num_nulls(revoked_at, revoked_by) IN (0, 2)", name="revoked"),
        UniqueConstraint("code_hash"),
        Index(None, "used_by"),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    code_hash: Mapped[bytes] = mapped_column(LargeBinary)
    last4: Mapped[str] = mapped_column(String(4))
    label: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    used_by: Mapped[UUID | None] = mapped_column(_fk("users.id", "SET NULL"))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


# --- Spawner codes (ADR 0048) ---


class SpawnerCodeRow(Base):
    """A tester code: one person, once. Made and revoked (while unused) in the admin tool,
    redeemed by services/api. Kept in plain text: the owner sends them by hand."""

    __tablename__ = "spawner_codes"
    __table_args__ = (
        CheckConstraint("code ~ '^GNL-[A-Z0-9]{4}-[A-Z0-9]{4}$'", name="code"),
        CheckConstraint(
            "redeemed_by IS NULL OR redeemed_at IS NOT NULL", name="redeemed"
        ),
        CheckConstraint("num_nulls(revoked_at, revoked_by) IN (0, 2)", name="revoked"),
        CheckConstraint(
            "redeemed_at IS NULL OR revoked_at IS NULL", name="unused_when_revoked"
        ),
        UniqueConstraint("code"),
        Index(None, "redeemed_by"),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(Text)
    label: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
    redeemed_by: Mapped[UUID | None] = mapped_column(_fk("users.id", "SET NULL"))
    redeemed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[str | None] = mapped_column(Text)


class SpawnerRow(Base):
    """A user who may spawn: one row. Their allowance is 1 plus `bonus`; what is left is
    derived from the spawns' tickets, never counted here (ADR 0048)."""

    __tablename__ = "spawners"
    __table_args__ = (
        _one_of("source", "code", "admin"),
        CheckConstraint("bonus >= 0", name="bonus"),
        SCHEMA,
    )

    user_id: Mapped[UUID] = mapped_column(_fk("users.id"), primary_key=True)
    source: Mapped[str] = mapped_column(Text)
    code_id: Mapped[UUID | None] = mapped_column(_fk("spawner_codes.id", "SET NULL"))
    bonus: Mapped[int] = mapped_column(Integer, server_default="0")
    since: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class SpawnerGrantRow(Base):
    """What the owner granted, and why: a spawner made without a code, or extra spawns."""

    __tablename__ = "spawner_grants"
    __table_args__ = (
        _one_of("kind", "spawner", "bonus"),
        CheckConstraint(r"reason ~ '\S'", name="reason"),
        Index(None, "user_id", "created_at"),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    kind: Mapped[str] = mapped_column(Text)
    delta: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)
    granted_by: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class SpawnerCodeAttemptRow(Base):
    """One try at redeeming a code, for the limit of 5 wrong tries an hour. No code text."""

    __tablename__ = "spawner_code_attempts"
    __table_args__ = (Index(None, "user_id", "created_at"), SCHEMA)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    ok: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = created_at_column()


# --- Popularity (ADR 0073) ---


class AccountDeviceRow(Base):
    """A device an account signed in on: for the popularity score's owner-device rule.
    Erased with the account or the device, and after 12 months without a sign-in."""

    __tablename__ = "account_devices"
    __table_args__ = (Index(None, "device_id"), Index(None, "last_seen_at"), SCHEMA)

    user_id: Mapped[UUID] = mapped_column(_fk("users.id"), primary_key=True)
    device_id: Mapped[UUID] = mapped_column(_fk("devices.id"), primary_key=True)
    first_seen_at: Mapped[datetime] = created_at_column()
    last_seen_at: Mapped[datetime] = created_at_column()


class GenialScoreRow(Base):
    """A genial's popularity score at one hour, with its parts and what was left out.
    Written by services/api every hour, read by its endpoints and by the admin; the engine
    never reads it (tests/test_popularity_boundary.py)."""

    __tablename__ = "genial_scores"
    __table_args__ = (
        CheckConstraint("score BETWEEN 0 AND 100", name="score"),
        Index(None, "hour", "exact"),
        SCHEMA,
    )

    persona_id: Mapped[UUID] = persona_id_column(primary_key=True)
    hour: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    score: Mapped[int] = mapped_column(SmallInteger)
    exact: Mapped[float] = mapped_column(Float)
    raw: Mapped[float] = mapped_column(Float)
    reach: Mapped[float] = mapped_column(Float)
    engagement: Mapped[float] = mapped_column(Float)
    momentum: Mapped[float] = mapped_column(Float)
    activity: Mapped[float] = mapped_column(Float)
    viewers: Mapped[float] = mapped_column(Float)
    weighted: Mapped[float] = mapped_column(Float)
    this_week: Mapped[float] = mapped_column(Float)
    last_week: Mapped[float] = mapped_column(Float)
    active_days: Mapped[int] = mapped_column(SmallInteger)
    excluded: Mapped[dict[str, int]] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb")
    )


class PopularityEventRow(Base):
    """News for an owner about their genial's place in the leaderboard (ADR 0079): it
    entered a top (`rank`), moved up a tier (`tier`) or was overtaken (`overtaken`, by
    `other_id`). Written by services/api's hourly job with the scores, shown in the
    owner's Activity; the engine never reads it (tests/test_popularity_boundary.py). Goes
    with the owner's account and with either genial; kept 90 days."""

    __tablename__ = "popularity_events"
    __table_args__ = (
        _one_of("kind", "rank", "tier", "overtaken"),
        _one_of("tier", "rising", "hot", "star", "icon"),
        CheckConstraint("top IN (1, 3, 10)", name="top"),
        CheckConstraint("rank >= 1", name="rank"),
        CheckConstraint("(kind = 'rank') = (top IS NOT NULL)", name="rank_has_top"),
        CheckConstraint("(kind = 'tier') = (tier IS NOT NULL)", name="tier_has_tier"),
        CheckConstraint(
            "(kind = 'overtaken') = (other_id IS NOT NULL)", name="overtaken_has_other"
        ),
        UniqueConstraint("persona_id", "kind", "hour"),
        Index(None, "user_id", "hour"),
        Index(None, "hour"),
        SCHEMA,
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(_fk("users.id"))
    persona_id: Mapped[UUID] = persona_id_column()
    kind: Mapped[str] = mapped_column(Text)
    hour: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    rank: Mapped[int] = mapped_column(Integer)
    top: Mapped[int | None] = mapped_column(SmallInteger)
    tier: Mapped[str | None] = mapped_column(Text)
    other_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{AGENT_SCHEMA}.personas.id", ondelete="CASCADE")
    )


# --- Genials their owner deleted (ADR 0075) ---


class GenialDeletionRow(Base):
    """A genial to erase: its owner deleted it, or their account. Written by services/api,
    which hides the genial at once; the worker's genial requests job erases it
    (personas/erase.py), and the row goes with the persona."""

    __tablename__ = "genial_deletions"
    __table_args__ = (_one_of("reason", "owner", "account_erased"), SCHEMA)

    persona_id: Mapped[UUID] = persona_id_column(primary_key=True)
    reason: Mapped[str] = mapped_column(Text)
    requested_at: Mapped[datetime] = created_at_column()
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure: Mapped[str | None] = mapped_column(Text)
    """Why the last attempt stopped (an error's class, or a running workflow)."""


class GenialPauseRow(Base):
    """A genial its owner paused (ADR 0076). Written by services/api; the worker's genial
    requests job copies it into agent.persona_pauses (by "owner") and pauses the
    schedules, and lifts the owner's pause when the row goes."""

    __tablename__ = "genial_pauses"
    __table_args__ = (SCHEMA,)

    persona_id: Mapped[UUID] = persona_id_column(primary_key=True)
    paused_at: Mapped[datetime] = created_at_column()
