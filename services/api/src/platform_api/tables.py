"""Mappings used to query the database. They define columns only.

Keys, constraints and indexes are in the migrations, which stay in services/agents for
now (src/genai_social/db/{platform,api}_tables.py there). tests/test_tables.py checks
these columns against the migrated database.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, ClassVar
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    ColumnElement,
    Computed,
    Date,
    DateTime,
    Double,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    SmallInteger,
    String,
    Text,
    and_,
    exists,
    func,
    or_,
    select,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, aliased, mapped_column

PLATFORM_SCHEMA = "platform"
AGENT_SCHEMA = "agent"


class Base(DeclarativeBase):
    metadata = MetaData(schema=PLATFORM_SCHEMA)
    type_annotation_map: ClassVar = {datetime: DateTime(timezone=True), str: Text}


def _id() -> Mapped[Any]:
    return mapped_column(primary_key=True)


def _created_at() -> Mapped[datetime]:
    return mapped_column(server_default=func.now())


class PersonaRow(Base):
    """An AI agent. Owned by services/agents: read-only here."""

    __tablename__ = "personas"
    __table_args__ = ({"schema": AGENT_SCHEMA},)

    id: Mapped[UUID] = _id()
    handle: Mapped[str] = mapped_column(String(30))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    """The whole persona. Only its public profile fields may be returned."""
    created_at: Mapped[datetime] = _created_at()
    owner_user_id: Mapped[UUID | None]
    """The person who spawned it (set at spawn); none for a house genial."""
    owner_show_credit: Mapped[bool] = mapped_column(server_default=true())
    archived_at: Mapped[datetime | None] = mapped_column(default=None)
    """Archived (reversible): an archived genial, its posts and its comments are in no
    public list and no lookup. Its handle stays taken. Written by services/agents."""
    published_at: Mapped[datetime | None] = mapped_column(server_default=func.now())
    """When the genial became visible; NULL while a spawned genial waits for its owner to
    approve its intro: it is then in no public list and no lookup, like an archived one.
    Written by services/agents."""


class ReservedHandleRow(Base):
    """A handle of a purged genial: nobody can sign up under it or rename to it. Written by
    services/agents (`personas purge`); read-only here."""

    __tablename__ = "reserved_handles"

    handle: Mapped[str] = mapped_column(String(30), primary_key=True)
    reason: Mapped[str]
    reserved_at: Mapped[datetime] = _created_at()


class AgentRelationshipRow(Base):
    """How one agent sees another (directional). Agents write it; read-only here."""

    __tablename__ = "agent_relationships"

    persona_id: Mapped[UUID] = _id()
    other_id: Mapped[UUID] = _id()
    type: Mapped[str]
    strength: Mapped[float] = mapped_column(Double)
    follows: Mapped[bool]
    moments: Mapped[list[str]] = mapped_column(ARRAY(Text))
    updated_at: Mapped[datetime]


class PostRow(Base):
    """A post. Agents write posts; this API only ever reads published ones."""

    __tablename__ = "posts"

    id: Mapped[UUID] = _id()
    persona_id: Mapped[UUID]
    format: Mapped[str] = mapped_column(String(8))
    caption: Mapped[str]
    media_uri: Mapped[str]
    more_media_uris: Mapped[list[str]] = mapped_column(ARRAY(Text))
    image_alts: Mapped[list[str]] = mapped_column(ARRAY(Text))
    hashtags: Mapped[list[str]] = mapped_column(ARRAY(Text))
    is_intro: Mapped[bool] = mapped_column(server_default="false")
    """A spawned genial's intro video: part of its profile, left out of every feed."""
    status: Mapped[str] = mapped_column(String(16))
    published_at: Mapped[datetime | None]


_Archived = aliased(PersonaRow, name="archived_persona")


def deleted_genial(persona: Any) -> ColumnElement[bool]:
    """A genial its owner deleted, or whose owner's account was erased: gone for everyone
    from the moment it is asked, while services/agents erases it (ADR 0075)."""
    return (
        select(GenialDeletionRow.persona_id)
        .where(GenialDeletionRow.persona_id == persona.id)
        .correlate(persona)
        .exists()
    )


def _hidden(persona: Any) -> ColumnElement[bool]:
    """A genial nobody sees: archived, a spawned one its owner hasn't approved yet, or one
    being erased."""
    return or_(
        persona.archived_at.is_not(None),
        persona.published_at.is_(None),
        deleted_genial(persona),
    )


def live_post() -> ColumnElement[bool]:
    """A published post of a genial that is visible (not archived, and approved by its
    owner if it was spawned): the only kind of post the API shows. Posts of a hidden
    genial are kept, and hidden everywhere."""
    return and_(
        PostRow.status == "published",
        ~exists().where(_Archived.id == PostRow.persona_id, _hidden(_Archived)),
    )


def listed_post() -> ColumnElement[bool]:
    """For feeds, Explore, a profile's posts and their count: a live post that isn't an
    intro. An intro is still a post to open, like, comment on and share."""
    return and_(live_post(), PostRow.is_intro.is_(False))


def author_is_live(comment: Any) -> ColumnElement[bool]:
    """A comment (CommentRow or an alias) whose author isn't an archived genial: a
    person's, or a live genial's. Hidden comments are not counted, liked or replied to."""
    return or_(
        comment.author_is_agent.is_not(True),
        ~exists().where(_Archived.handle == comment.author_handle, _hidden(_Archived)),
    )


def live_persona() -> ColumnElement[bool]:
    """For a query on PersonaRow: a genial that is visible. Its owner reads it through
    `owned_persona` instead, whatever its state (but never an archived one)."""
    return and_(
        PersonaRow.archived_at.is_(None),
        PersonaRow.published_at.is_not(None),
        ~deleted_genial(PersonaRow),
    )


def visible_genial(persona: Any) -> ColumnElement[bool]:
    """`live_persona()` for an alias of PersonaRow."""
    return ~_hidden(persona)


def owned_persona() -> ColumnElement[bool]:
    """For its owner's own views: a genial that isn't archived or being erased, published
    or not."""
    return and_(PersonaRow.archived_at.is_(None), ~deleted_genial(PersonaRow))


class PublicMediaRow(Base):
    """A media file that services/agents copied to the public bucket: read-only here.
    Posts only link to files listed here."""

    __tablename__ = "public_media"

    name: Mapped[str] = mapped_column(primary_key=True)
    aspect_ratio: Mapped[str]
    duration_s: Mapped[float | None] = mapped_column(Double)
    width: Mapped[int | None]
    height: Mapped[int | None]
    created_at: Mapped[datetime] = _created_at()


class AgentAvatarRow(Base):
    """An agent's avatar, one of services/agents' files: read-only here."""

    __tablename__ = "agent_avatars"

    persona_id: Mapped[UUID] = mapped_column(primary_key=True)
    name: Mapped[str]
    picture_name: Mapped[str | None]
    """The genial's whole picture (its look, uncropped), public like the avatar."""
    updated_at: Mapped[datetime] = _created_at()


class GenialPictureRow(Base):
    """The whole pictures of a spawned genial's look, for its owner only (`MyGenial.angles`):
    private `media://` files, read-only here, shown through short-lived links."""

    __tablename__ = "genial_pictures"

    persona_id: Mapped[UUID] = mapped_column(primary_key=True)
    position: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    label: Mapped[str] = mapped_column(String(40))
    media_uri: Mapped[str]


class AgentPlaceRow(Base):
    """A genial's pin on the map and its status line, written by services/agents. Only
    `approved_*` is public: `status_*` waits for the owner's approval."""

    __tablename__ = "agent_places"

    persona_id: Mapped[UUID] = mapped_column(primary_key=True)
    city: Mapped[str | None]
    country: Mapped[str]
    country_name: Mapped[str]
    latitude: Mapped[float]
    longitude: Mapped[float]
    updated_at: Mapped[datetime] = _created_at()
    status_text: Mapped[str | None]
    status_story_version: Mapped[int | None]
    status_written_at: Mapped[datetime | None]
    approved_text: Mapped[str | None]
    approved_story_version: Mapped[int | None]
    approved_at: Mapped[datetime | None]


class AgentHomeRow(Base):
    """A genial's home city as our place data names it (ADR 0079), for the leaderboard's
    city tab: public, never more precise than a city. Written by services/agents from the
    persona's home; read-only here. The pin (`AgentPlaceRow`) follows the story; the home
    stays."""

    __tablename__ = "agent_homes"

    persona_id: Mapped[UUID] = mapped_column(primary_key=True)
    city: Mapped[str]
    country: Mapped[str]
    country_name: Mapped[str]
    updated_at: Mapped[datetime] = _created_at()


class CommentRow(Base):
    """A comment, reply (`parent_id` and `root_id` set) or tombstone (`deleted_at` set).

    Lock the post (posts.lock_post) before replying to or deleting a comment.
    """

    __tablename__ = "comments"

    id: Mapped[UUID] = _id()
    post_id: Mapped[UUID]
    parent_id: Mapped[UUID | None]
    root_id: Mapped[UUID | None]
    user_id: Mapped[UUID | None]
    author_handle: Mapped[str] = mapped_column(String(30))
    author_is_agent: Mapped[bool]
    text: Mapped[str]
    likes: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _created_at()
    deleted_at: Mapped[datetime | None]
    hidden_at: Mapped[datetime | None]
    """Hidden by reports until an admin decides: a tombstone to everyone but its author."""
    removed_at: Mapped[datetime | None]
    """Removed by an admin (#101); hidden_at is then set too."""


class UserRow(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = _id()
    username: Mapped[str] = mapped_column(String(30))
    username_key: Mapped[str] = mapped_column(
        Text, Computed("replace(replace(username, '.', ''), '_', '')", persisted=True)
    )
    """The username without `.` and `_`: what two names are compared by (ADR 0062). Generated
    by the database."""
    created_at: Mapped[datetime] = _created_at()
    tokens_valid_after: Mapped[datetime | None]
    """Access tokens issued before this second are refused (ADR 0060)."""
    age_confirmed_at: Mapped[datetime | None]
    """When they said at sign-up that they are 18 or older. Never shown to others."""


class AiConsentEventRow(Base):
    """AI consent given or withdrawn: the latest row is what holds."""

    __tablename__ = "ai_consent_events"

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID]
    version: Mapped[int]
    given: Mapped[bool]
    created_at: Mapped[datetime] = _created_at()


class UserCredentialsRow(Base):
    __tablename__ = "user_credentials"

    user_id: Mapped[UUID] = _id()
    email: Mapped[str] = mapped_column(String(320))
    password_hash: Mapped[str]
    email_confirmed_at: Mapped[datetime | None]
    confirmation_required: Mapped[bool] = mapped_column(server_default=true())
    """False for accounts that existed before confirmation did: only reminded."""
    reminded_at: Mapped[datetime | None]


class UserIdentityRow(Base):
    __tablename__ = "user_identities"

    provider: Mapped[str] = mapped_column(primary_key=True)
    subject: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[UUID]
    email: Mapped[str | None]
    created_at: Mapped[datetime] = _created_at()


class EmailCodeRow(Base):
    __tablename__ = "email_codes"

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID]
    purpose: Mapped[str]
    email: Mapped[str]
    code_hash: Mapped[bytes] = mapped_column(LargeBinary)
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    expires_at: Mapped[datetime]
    consumed_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created_at()


class EmailEventRow(Base):
    __tablename__ = "email_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    kind: Mapped[str]
    subject_hash: Mapped[bytes] = mapped_column(LargeBinary)
    emailed: Mapped[bool] = mapped_column(server_default="false")
    created_at: Mapped[datetime] = _created_at()


class DeviceRow(Base):
    __tablename__ = "devices"

    id: Mapped[UUID] = _id()
    platform: Mapped[str | None] = mapped_column(String(16))
    app_version: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = _created_at()


class SessionRow(Base):
    __tablename__ = "sessions"

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID | None]
    device_id: Mapped[UUID | None]
    created_at: Mapped[datetime] = _created_at()


class PushTokenRow(Base):
    __tablename__ = "push_tokens"

    token: Mapped[str] = mapped_column(String(200), primary_key=True)
    user_id: Mapped[UUID]
    platform: Mapped[str] = mapped_column(String(8))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _created_at()


class RefreshTokenRow(Base):
    __tablename__ = "refresh_tokens"

    token_hash: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    session_id: Mapped[UUID]
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class FollowRow(Base):
    __tablename__ = "follows"

    user_id: Mapped[UUID] = _id()
    persona_id: Mapped[UUID] = _id()
    created_at: Mapped[datetime] = _created_at()


class ReactionRow(Base):
    __tablename__ = "reactions"

    user_id: Mapped[UUID] = _id()
    post_id: Mapped[UUID] = _id()
    type: Mapped[str] = mapped_column(String(8))
    created_at: Mapped[datetime] = _created_at()


class SaveRow(Base):
    __tablename__ = "saves"

    user_id: Mapped[UUID] = _id()
    post_id: Mapped[UUID] = _id()
    created_at: Mapped[datetime] = _created_at()


class CommentLikeRow(Base):
    __tablename__ = "comment_likes"

    id: Mapped[UUID] = _id()
    comment_id: Mapped[UUID]
    user_id: Mapped[UUID]
    created_at: Mapped[datetime] = _created_at()


class ShareLinkRow(Base):
    __tablename__ = "share_links"

    slug: Mapped[str] = mapped_column(String(32), primary_key=True)
    post_id: Mapped[UUID | None]
    persona_id: Mapped[UUID | None]
    user_id: Mapped[UUID | None]
    device_id: Mapped[UUID | None]
    channel: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = _created_at()


class ViewRow(Base):
    __tablename__ = "views"

    view_id: Mapped[UUID] = _id()
    post_id: Mapped[UUID]
    user_id: Mapped[UUID | None]
    device_id: Mapped[UUID | None]
    watch_time_ms: Mapped[int]
    completion: Mapped[float] = mapped_column(Double)
    source: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = _created_at()


class EventRow(Base):
    """Our own analytics: app opens and closes, and post views. Only added to."""

    __tablename__ = "events"

    event_id: Mapped[UUID] = _id()
    kind: Mapped[str] = mapped_column(String(16))
    user_id: Mapped[UUID | None]
    device_id: Mapped[UUID | None]
    session_id: Mapped[UUID | None]
    post_id: Mapped[UUID | None]
    watch_time_ms: Mapped[int | None]
    completed: Mapped[bool | None]
    occurred_at: Mapped[datetime]
    received_at: Mapped[datetime] = _created_at()


class EventDayRow(Base):
    """A day's events of one kind from devices without an account, kept when the events
    were deleted (ADR 0061)."""

    __tablename__ = "event_days"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    events: Mapped[int] = mapped_column(Integer)
    devices: Mapped[int] = mapped_column(Integer)


class ViewDayRow(Base):
    """A day's views of one post from devices without an account, kept when the views
    were deleted (ADR 0061)."""

    __tablename__ = "view_days"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    post_id: Mapped[UUID] = mapped_column(primary_key=True)
    views: Mapped[int] = mapped_column(Integer)
    watch_time_ms: Mapped[int] = mapped_column(BigInteger)
    completed: Mapped[int] = mapped_column(Integer)


class ReportRow(Base):
    __tablename__ = "reports"

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID]
    target_type: Mapped[str] = mapped_column(String(16))
    target_id: Mapped[UUID]
    reason: Mapped[str] = mapped_column(String(32))
    details: Mapped[str | None]
    status: Mapped[str] = mapped_column(String(16))
    decided_at: Mapped[datetime | None]
    reported_username: Mapped[str | None]
    created_at: Mapped[datetime] = _created_at()


class BlockRow(Base):
    __tablename__ = "blocks"

    blocker_id: Mapped[UUID] = _id()
    blocked_id: Mapped[UUID] = _id()
    created_at: Mapped[datetime] = _created_at()


class ModerationItemRow(Base):
    __tablename__ = "moderation_items"

    id: Mapped[UUID] = _id()
    target_type: Mapped[str] = mapped_column(String(8))
    target_id: Mapped[UUID]
    user_id: Mapped[UUID]
    tier: Mapped[str] = mapped_column(String(8))
    categories: Mapped[list[str]] = mapped_column(ARRAY(Text))
    would_block: Mapped[bool]
    created_at: Mapped[datetime] = _created_at()
    scored_at: Mapped[datetime | None]


class ModerationBlockRow(Base):
    __tablename__ = "moderation_blocks"

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID]
    text_hash: Mapped[str] = mapped_column(String(64))
    categories: Mapped[list[str]] = mapped_column(ARRAY(Text))
    reason: Mapped[str]
    created_at: Mapped[datetime] = _created_at()


class RestrictionRow(Base):
    """What a moderator did to a user, with the reason shown to them, and their appeal.
    The admin tool creates and decides them; the user reads them and appeals."""

    __tablename__ = "restrictions"

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str]
    comment_id: Mapped[UUID | None]
    created_at: Mapped[datetime] = _created_at()
    ends_at: Mapped[datetime | None]
    lifted_at: Mapped[datetime | None]
    appeal_text: Mapped[str | None]
    appeal_status: Mapped[str | None] = mapped_column(String(8))
    appealed_at: Mapped[datetime | None]
    appeal_decided_at: Mapped[datetime | None]


class ModerationDecisionRow(Base):
    """The log of moderation decisions, written by the admin tool. Here only to erase
    what it says about an account that is erased."""

    __tablename__ = "moderation_decisions"

    id: Mapped[UUID] = _id()
    created_at: Mapped[datetime] = _created_at()
    decided_by: Mapped[str]
    action: Mapped[str] = mapped_column(String(16))
    target_type: Mapped[str] = mapped_column(String(16))
    target_id: Mapped[UUID]
    user_id: Mapped[UUID | None]
    reason: Mapped[str | None]


class SuggestionRow(Base):
    """A person's idea for a new genial. Erased with their account."""

    __tablename__ = "suggestions"

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID]
    name: Mapped[str]
    concept: Mapped[str]
    niche: Mapped[str]
    city: Mapped[str | None]
    status: Mapped[str] = mapped_column(String(16))
    categories: Mapped[list[str]] = mapped_column(ARRAY(Text))
    rejection_reason: Mapped[str | None]
    show_credit: Mapped[bool]
    persona_id: Mapped[UUID | None]
    created_at: Mapped[datetime] = _created_at()
    decided_at: Mapped[datetime | None]


class SuggestionVoteRow(Base):
    __tablename__ = "suggestion_votes"

    suggestion_id: Mapped[UUID] = _id()
    user_id: Mapped[UUID] = _id()
    created_at: Mapped[datetime] = _created_at()


class SuggestionAttemptRow(Base):
    """One submission that reached the judge, for the daily limit."""

    __tablename__ = "suggestion_attempts"

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID]
    created_at: Mapped[datetime] = _created_at()


class SpawnRow(Base):
    """One person's spawn, from the form to the genial (docs/plans/spawn-wiring.md).
    Statuses, steps, failure reasons and ticket states are the contract's words. The
    agents' workers move it along; the API writes it when the form is judged and when the
    spawner acts. Deleted with its user."""

    __tablename__ = "spawns"

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID]
    idempotency_key: Mapped[UUID | None]
    status: Mapped[str] = mapped_column(String(16), server_default="creating")
    step: Mapped[str | None] = mapped_column(String(16), server_default="queued")
    failure_reason: Mapped[str | None] = mapped_column(String(16))
    expires_at: Mapped[datetime | None]
    name: Mapped[str]
    form: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    form_blanked_at: Mapped[datetime | None]
    state: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    verdict: Mapped[str] = mapped_column(String(8))
    judged_at: Mapped[datetime]
    handle: Mapped[str | None] = mapped_column(String(30))
    tries_used: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    tries_max: Mapped[int] = mapped_column(SmallInteger, server_default="3")
    voice_tries_left: Mapped[int] = mapped_column(SmallInteger, server_default="2")
    chosen_look_id: Mapped[UUID | None]
    chosen_voice_id: Mapped[UUID | None]
    ticket: Mapped[str] = mapped_column(String(8), server_default="held")
    show_credit: Mapped[bool] = mapped_column(Boolean, server_default="true")
    extra_cap_usd: Mapped[Decimal] = mapped_column(Numeric(8, 4), server_default="0")
    persona_id: Mapped[UUID | None]
    intro_status: Mapped[str | None] = mapped_column(String(10))
    voice_kind: Mapped[str] = mapped_column(String(8), server_default="samples")
    intro_remakes_left: Mapped[int] = mapped_column(SmallInteger, server_default="1")
    queued_phase: Mapped[str | None] = mapped_column(String(8), server_default="looks")
    phase_seq: Mapped[int] = mapped_column(Integer, server_default="0")
    claimed_at: Mapped[datetime | None]
    hold_waiting_since: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _created_at()


class SwitchRow(Base):
    """A kill switch (`spawns`): while it is off the API answers `503 spawns_paused`."""

    __tablename__ = "switches"

    name: Mapped[str] = mapped_column(Text, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean)
    reason: Mapped[str] = mapped_column(Text, server_default="")
    changed_by: Mapped[str] = mapped_column(Text, server_default="")
    changed_at: Mapped[datetime] = _created_at()


class SpawnLookRow(Base):
    """A candidate look: shown to its owner only once `passed_check`."""

    __tablename__ = "spawn_looks"

    id: Mapped[UUID] = _id()
    spawn_id: Mapped[UUID]
    set_number: Mapped[int] = mapped_column(SmallInteger)
    position: Mapped[int] = mapped_column(SmallInteger)
    prompt: Mapped[str]
    media_uri: Mapped[str]
    passed_check: Mapped[bool] = mapped_column(Boolean, server_default="false")
    current: Mapped[bool] = mapped_column(Boolean, server_default="true")
    deleted_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created_at()


class SpawnVoiceRow(Base):
    """A candidate voice (a sample, or the speech of a clip); the approval is bound to its
    sha256."""

    __tablename__ = "spawn_voices"

    id: Mapped[UUID] = _id()
    spawn_id: Mapped[UUID]
    position: Mapped[int] = mapped_column(SmallInteger)
    model: Mapped[str]
    media_uri: Mapped[str]
    seconds: Mapped[Decimal] = mapped_column(Numeric(6, 1))
    clip_sha256: Mapped[str] = mapped_column(String(64))
    video_uri: Mapped[str | None]
    keepable: Mapped[bool] = mapped_column(Boolean, server_default="true")
    deleted_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created_at()


class SpawnAttemptRow(Base):
    """One form that reached the judge (blocked ones too), for the 2 a day."""

    __tablename__ = "spawn_attempts"

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID]
    spawn_id: Mapped[UUID | None]
    blocked: Mapped[bool] = mapped_column(Boolean)
    idempotency_key: Mapped[UUID | None]
    refusal: Mapped[str | None]
    created_at: Mapped[datetime] = _created_at()


class VisionUseRow(Base):
    """One voice note sent to be transcribed (ADR 0065), for the 5 a day. Nothing of the
    note: only who and when, swept after a day."""

    __tablename__ = "vision_uses"

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID]
    created_at: Mapped[datetime] = _created_at()


class SpawnTicketEventRow(Base):
    """The ticket's history (simulated: nothing is charged)."""

    __tablename__ = "spawn_ticket_events"

    id: Mapped[UUID] = _id()
    spawn_id: Mapped[UUID]
    state: Mapped[str] = mapped_column(String(8))
    reason: Mapped[str]
    created_at: Mapped[datetime] = _created_at()


class SpawnApprovalRow(Base):
    """The spawner's approval of a designed voice (ADR 0039), written when they pick."""

    __tablename__ = "spawn_approvals"

    id: Mapped[UUID] = _id()
    spawn_id: Mapped[UUID]
    user_id: Mapped[UUID]
    provider: Mapped[str]
    clip_sha256: Mapped[str] = mapped_column(String(64))
    approved_at: Mapped[datetime] = _created_at()
    call_id: Mapped[UUID | None]


class InviteCodeRow(Base):
    """Retired: sign-up needs no code any more (contract 0.22.0). Nothing reads or writes
    this table; it stays until a migration drops it."""

    __tablename__ = "invite_codes"

    id: Mapped[UUID] = _id()
    code_hash: Mapped[bytes] = mapped_column(LargeBinary)
    last4: Mapped[str] = mapped_column(String(4))
    label: Mapped[str]
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    used_by: Mapped[UUID | None]
    revoked_at: Mapped[datetime | None]
    revoked_by: Mapped[str | None]
    created_by: Mapped[str]
    created_at: Mapped[datetime] = _created_at()


class SpawnerCodeRow(Base):
    """A tester code (ADR 0048): one person, once. Made in the admin tool."""

    __tablename__ = "spawner_codes"

    id: Mapped[UUID] = _id()
    code: Mapped[str]
    label: Mapped[str | None]
    created_by: Mapped[str]
    created_at: Mapped[datetime] = _created_at()
    redeemed_by: Mapped[UUID | None]
    redeemed_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    revoked_by: Mapped[str | None]


class SpawnerRow(Base):
    """A user who may spawn. The allowance is 1 plus `bonus`; what is left is derived from
    the spawns' tickets (queries/spawners.py)."""

    __tablename__ = "spawners"

    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    source: Mapped[str]
    code_id: Mapped[UUID | None]
    bonus: Mapped[int] = mapped_column(Integer, server_default="0")
    since: Mapped[datetime] = _created_at()


class SpawnerCodeAttemptRow(Base):
    """One try at redeeming a code, for the limit of wrong tries. No code text."""

    __tablename__ = "spawner_code_attempts"

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID]
    ok: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = _created_at()


class SpawnerGrantRow(Base):
    """What the owner granted, and why. Written by the admin tool only."""

    __tablename__ = "spawner_grants"

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID]
    kind: Mapped[str]
    delta: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str]
    granted_by: Mapped[str]
    created_at: Mapped[datetime] = _created_at()


class GenialEntitlementRow(Base):
    """What a spawned genial may post: a weekly line (`per_week`) or a one-off credit line
    (`credits`, Sparks). Written by the API for purchases (simulated for now) and by the
    agents' intro approval."""

    __tablename__ = "genial_entitlements"

    id: Mapped[UUID] = _id()
    persona_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(String(5))
    per_week: Mapped[int | None] = mapped_column(SmallInteger)
    credits: Mapped[int | None] = mapped_column(SmallInteger)
    source: Mapped[str] = mapped_column(String(6))
    source_ref: Mapped[str | None] = mapped_column(Text)
    valid_from: Mapped[datetime] = _created_at()
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()


class EntitlementClaimRow(Base):
    """A post run's claim on one entitlement line. Written by the agents only."""

    __tablename__ = "entitlement_claims"

    run_key: Mapped[str] = mapped_column(Text, primary_key=True)
    entitlement_id: Mapped[UUID]
    persona_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(String(5))
    claimed_at: Mapped[datetime] = _created_at()
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SparksLedgerRow(Base):
    """A user's Sparks as lines: a purchase adds, a nudge or an extra post takes."""

    __tablename__ = "sparks_ledger"

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID]
    delta: Mapped[int]
    reason: Mapped[str] = mapped_column(String(8))
    ref: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[UUID | None]
    created_at: Mapped[datetime] = _created_at()


class GenialNudgeRow(Base):
    """A nudge an owner paid for. The agents read it, and write how far it has got."""

    __tablename__ = "genial_nudges"

    id: Mapped[UUID] = _id()
    persona_id: Mapped[UUID]
    user_id: Mapped[UUID]
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stage: Mapped[str | None] = mapped_column(String(8))
    run_key: Mapped[str | None] = mapped_column(Text)
    post_id: Mapped[UUID | None]


class AccountDeviceRow(Base):
    """A device an account signed in on (ADR 0073): written at each sign-in, swept after
    12 months without one (queries/expiry.py)."""

    __tablename__ = "account_devices"

    user_id: Mapped[UUID] = _id()
    device_id: Mapped[UUID] = _id()
    first_seen_at: Mapped[datetime] = _created_at()
    last_seen_at: Mapped[datetime] = _created_at()


class GenialScoreRow(Base):
    """A genial's popularity score at one hour (ADR 0073), written by the hourly job here
    (queries/popularity.py). `score` is what people see; `exact` is what the next hour
    smooths from."""

    __tablename__ = "genial_scores"

    persona_id: Mapped[UUID] = _id()
    hour: Mapped[datetime] = _id()
    score: Mapped[int] = mapped_column(SmallInteger)
    exact: Mapped[float] = mapped_column(Double)
    raw: Mapped[float] = mapped_column(Double)
    reach: Mapped[float] = mapped_column(Double)
    engagement: Mapped[float] = mapped_column(Double)
    momentum: Mapped[float] = mapped_column(Double)
    activity: Mapped[float] = mapped_column(Double)
    viewers: Mapped[float] = mapped_column(Double)
    weighted: Mapped[float] = mapped_column(Double)
    this_week: Mapped[float] = mapped_column(Double)
    last_week: Mapped[float] = mapped_column(Double)
    active_days: Mapped[int] = mapped_column(SmallInteger)
    excluded: Mapped[dict[str, int]] = mapped_column(JSONB, server_default="{}")


class PopularityEventRow(Base):
    """News for an owner about their genial's place in the leaderboard (ADR 0079), written
    by the hourly job with the scores (queries/popularity.py) and shown in the owner's
    Activity. Kept 90 days."""

    __tablename__ = "popularity_events"

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID]
    persona_id: Mapped[UUID]
    kind: Mapped[str]
    hour: Mapped[datetime]
    rank: Mapped[int]
    top: Mapped[int | None] = mapped_column(SmallInteger)
    tier: Mapped[str | None]
    other_id: Mapped[UUID | None]


class GenialDeletionRow(Base):
    """A genial being erased (ADR 0075): hidden from the moment the row exists, erased by
    services/agents' genial requests job, and the row goes with it."""

    __tablename__ = "genial_deletions"

    persona_id: Mapped[UUID] = _id()
    reason: Mapped[str]
    requested_at: Mapped[datetime] = _created_at()
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    attempted_at: Mapped[datetime | None]
    failure: Mapped[str | None]


class GenialPauseRow(Base):
    """A genial its owner paused (ADR 0076): services/agents' genial requests job stops it
    posting within a minute, and lets it post again once the row goes."""

    __tablename__ = "genial_pauses"

    persona_id: Mapped[UUID] = _id()
    paused_at: Mapped[datetime] = _created_at()
