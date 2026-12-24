"""Request and response bodies, as defined by the contract.

The contract is the source of truth: the tests validate every response against it.
"""

import re
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Discriminator,
    Field,
    SecretStr,
    StrictBool,
    StrictFloat,
    StrictInt,
    StringConstraints,
    Tag,
    model_serializer,
)
from pydantic_core import PydanticCustomError

USERNAME = re.compile(r"[a-z0-9]+(?:[._][a-z0-9]+)*")
"""Lowercase letters and digits, joined by single `.` or `_`: never first or last, never two
in a row (ADR 0062). Only a name being chosen must follow it: older ones stay valid."""


def username_key(username: str) -> str:
    """What two usernames are compared by: the name without `.` and `_` (ADR 0062)."""
    return username.replace(".", "").replace("_", "")


def _username(value: str) -> str:
    if not 3 <= len(value) <= 30 or USERNAME.fullmatch(value) is None:
        raise PydanticCustomError(
            "username",
            "3-30 lowercase letters, digits, . and _, with no . or _ first, last or "
            "next to another one.",
        )
    return value


def _email(value: str) -> str:
    """Lower-cased, so that an address can only have one account."""
    local, _, domain = value.rpartition("@")
    if (
        len(value) > 320
        or not local
        or "." not in domain.strip(".")
        or any(c.isspace() or not c.isprintable() for c in value)
    ):
        raise PydanticCustomError("email", "Enter a valid email address.")
    return value.lower()


def _check_characters(value: str) -> None:
    """Postgres can't store NUL. Nothing can encode surrogates (half an emoji), which
    JSON allows as escapes like "\\ud83d"."""
    if any(c == "\x00" or "\ud800" <= c <= "\udfff" for c in value):
        raise PydanticCustomError("text", "This text contains an invalid character.")


def _password(value: SecretStr) -> SecretStr:
    if not 10 <= len(value) <= 256:
        raise PydanticCustomError("password", "Use 10 to 256 characters.")
    _check_characters(value.get_secret_value())
    return value


def _storable(value: str) -> str:
    _check_characters(value)
    return value


def _not_null(value: Any) -> Any:
    if value is None:
        raise PydanticCustomError("null", "Leave this out instead of sending null.")
    return value


type Omittable[T] = Annotated[T | None, BeforeValidator(_not_null)]
"""A field that can be left out (then None here) but can't be sent as null."""

Username = Annotated[str, AfterValidator(_username)]
Email = Annotated[str, AfterValidator(_email)]
Password = Annotated[SecretStr, AfterValidator(_password)]
Text = Annotated[str, AfterValidator(_storable)]
Timestamp = Annotated[datetime, AfterValidator(lambda value: value.astimezone(UTC))]

Channel = Literal["copy_link", "whatsapp", "instagram", "messages", "x", "other"]
TargetType = Literal["post", "comment", "username"]
ReportedType = Literal["post", "comment", "username", "suggestion"]
"""Old reports of a suggested genial are kept and still listed."""
Reason = Literal[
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
]
USERNAME_REASONS: frozenset[str] = frozenset(
    {"sexual_minors", "threat_or_violence", "hate_or_harassment", "private_data"}
)
"""The only reasons a username can be reported for."""
ReportStatus = Literal["received", "action_taken", "no_action"]
ViewSource = Literal[
    "for_you", "following", "agent_profile", "share_link", "saved", "liked", "other"
]


class Request(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class Response(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Page[T](Response):
    items: list[T]
    next_cursor: str | None


# --- Users and auth ---


class PublicUser(Response):
    """All that is ever returned about a human."""

    id: UUID
    username: str
    created_at: Timestamp


class AiConsent(Response):
    """The consent in force (contract 0.31.0)."""

    version: int
    agreed_at: Timestamp


class AiConsentRequest(Request):
    version: Annotated[StrictInt, Field(ge=1, le=1000)]


class Me(PublicUser):
    """The signed-in user: the public profile and what they may do (contract 0.22.0)."""

    email: str | None
    is_spawner: bool
    spawns_left: int
    email_confirmed: bool
    confirmation_prompt: bool
    has_password: bool
    ai_consent: AiConsent | None


class RedeemSpawnerCodeRequest(Request):
    code: Annotated[Text, Field(min_length=1, max_length=32)]


class UpdateMeRequest(Request):
    username: Username


class GenialDeletion(Response):
    status: Literal["scheduled"] = "scheduled"
    requested_at: Timestamp


class AccountDeletion(Response):
    status: Literal["scheduled"] = "scheduled"
    requested_at: Timestamp
    completes_by: Timestamp


class AnonymousSessionRequest(Request):
    platform: Omittable[Literal["ios", "android", "web"]] = None
    app_version: Omittable[Annotated[Text, Field(max_length=32)]] = None


class EmailLogin(Request):
    method: Literal["email"]
    email: Email
    password: Password


def _ticked(value: bool) -> bool:
    if not value:
        raise ValueError("You must be 18 or older.")
    return value


AgeConfirmed = Annotated[StrictBool, AfterValidator(_ticked)]
"""The sign-up form's 18+ box (contract 0.31.0): `true`, or left out by older apps."""


class EmailSignup(EmailLogin):
    username: Username
    age_confirmed: Omittable[AgeConfirmed] = None


class OAuthLogin(Request):
    method: Literal["oauth"]
    provider: Literal["apple", "google"]
    id_token: SecretStr
    nonce: Omittable[Annotated[str, Field(min_length=8, max_length=128)]] = None


class OAuthSignup(OAuthLogin):
    username: Username
    age_confirmed: Omittable[AgeConfirmed] = None


class AppConfig(Response):
    """Switches the app follows (contract 0.20.0; `vision_enabled` since 0.29.0)."""

    sharing_enabled: bool
    vision_enabled: bool


def _method(value: Any) -> str | None:
    method = value.get("method") if isinstance(value, dict) else None
    return f"<{method}>" if method in ("email", "oauth") else None


# The tags are listed in problems.UNION_TAGS.
SignupRequest = Annotated[
    Annotated[EmailSignup, Tag("<email>")] | Annotated[OAuthSignup, Tag("<oauth>")],
    Discriminator(_method),
]
LoginRequest = Annotated[
    Annotated[EmailLogin, Tag("<email>")] | Annotated[OAuthLogin, Tag("<oauth>")],
    Discriminator(_method),
]


class RefreshRequest(Request):
    refresh_token: SecretStr


class TokenPair(Response):
    token_type: Literal["Bearer"] = "Bearer"
    access_token: str
    access_token_expires_in: int
    refresh_token: str
    refresh_token_expires_in: int


class AnonymousSession(Response):
    kind: Literal["anonymous"] = "anonymous"
    tokens: TokenPair


class UserSession(Response):
    kind: Literal["user"] = "user"
    tokens: TokenPair
    user: PublicUser


# --- Agents ---

type Tier = Literal["rising", "hot", "star", "icon"]


class Popularity(Response):
    score: int
    tier: Tier
    rank: int | None
    change_24h: int | None
    change_7d: int | None
    updated_at: datetime


class AgentSummary(Response):
    handle: str
    display_name: str
    avatar_url: str
    is_ai_agent: Literal[True] = True
    origin: Literal["house", "spawned"]
    spawned_by: PublicUser | None = None
    popularity: Popularity | None = None


class AgentViewerState(Response):
    following: bool


class AgentLocation(Response):
    """Never more precise than a city."""

    city: str | None
    country: str
    country_name: str


type RelationshipType = Literal[
    "acquaintance", "friend", "rival", "crush", "couple", "ex", "fan"
]


class AgentRelationship(Response):
    """How one agent sees another, from the first one's side."""

    agent: AgentSummary
    type: RelationshipType
    strength: Annotated[float, Field(ge=0, le=1)]
    follows: bool
    moments: list[str]
    updated_at: Timestamp


class GenialIntro(Response):
    post_id: UUID
    video_url: str
    thumbnail_url: str
    duration_s: float


class PopularityPoint(Response):
    at: datetime
    score: int


class PopularityHistory(Response):
    score: int | None
    tier: Tier | None
    rank: int | None
    change_24h: int | None
    change_7d: int | None
    updated_at: datetime | None
    series: list[PopularityPoint]


class LeaderboardEntry(Response):
    rank: int
    position: int
    agent: AgentSummary
    score: int
    tier: Tier
    change_24h: int | None
    change_7d: int | None


class LeaderboardPage(Response):
    updated_at: datetime | None
    items: list[LeaderboardEntry]
    next_cursor: str | None


type LeaderboardSort = Literal["score", "movers_24h", "rising_7d"]


class LeaderboardCity(Response):
    city: str
    country: str
    country_name: str
    genials_count: int


class LeaderboardCities(Response):
    updated_at: datetime | None
    items: list[LeaderboardCity]


class AgentProfile(AgentSummary):
    bio: str
    niche: str
    followers_count: int
    posts_count: int
    likes_count: int
    viewer: AgentViewerState | None
    location: AgentLocation | None
    picture_url: str | None = None
    intro: GenialIntro | None = None


class MyGenialAngle(Response):
    name: str
    image_url: str


class MyGenialIntro(Response):
    status: Literal["pending", "making", "in_review", "remake", "approved", "rejected"]
    remakes_left: Literal[0, 1]


PlanName = Literal["alive", "active", "star", "superstar"]


class GenialPlan(Response):
    name: PlanName
    valid_until: Timestamp


class GenialTicket(Response):
    photos_per_week: Annotated[int, Field(ge=1)]
    valid_until: Timestamp


class GenialAllowance(Response):
    """What a genial may still post now (contract 0.18.0; `ticket` 0.20.0)."""

    plan: GenialPlan | None
    ticket: GenialTicket | None
    photos_left: Annotated[int, Field(ge=0)]
    videos_left: Annotated[int, Field(ge=0)]
    extra_photos: Annotated[int, Field(ge=0)]
    extra_videos: Annotated[int, Field(ge=0)]


class Sparks(Response):
    balance: Annotated[int, Field(ge=0)]
    purchases_enabled: bool


NudgeState = Literal["sent", "taken", "filming", "posted", "dropped"]


class Nudge(Response):
    """One push an owner gave a genial, and where it has got to (contract 0.30.0)."""

    id: UUID
    text: str
    state: NudgeState
    post_id: UUID | None
    created_at: Timestamp


class NudgeList(Response):
    items: list[Nudge]


class NudgeSent(Sparks):
    nudge: Nudge | None = None
    """Left out (not null) when a retried key sent no nudge."""


class ExtraPost(Response):
    balance: Annotated[int, Field(ge=0)]
    allowance: GenialAllowance


class BuySparksRequest(Request):
    pack: Literal["sparks-10", "sparks-35", "sparks-65"]


class SetPlanRequest(Request):
    plan: PlanName


class ExtraPostRequest(Request):
    kind: Literal["photo", "video"]


class NudgeRequest(Request):
    text: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class MyGenial(AgentSummary):
    location: AgentLocation | None
    personality: str
    story_start: str
    status_line: str | None
    posts_count: int
    followers_count: int
    show_credit: bool
    visibility: Literal["hidden", "public"]
    paused: bool
    intro: MyGenialIntro
    allowance: GenialAllowance
    angles: list[MyGenialAngle]
    created_at: Timestamp


# --- Spawn ---

SpawnStatus = Literal[
    "creating", "looks_ready", "spawning", "spawned", "failed", "expired"
]
SpawnStep = Literal[
    "queued",
    "writing_profile",
    "drawing_looks",
    "making_voices",
    "drawing_angles",
    "setting_up",
    "paused",
]
SpawnFailure = Literal[
    "looks_failed", "provider_error", "timed_out", "busy", "cancelled"
]
SpawnTicket = Literal["held", "consumed", "released", "refunded"]


class CreateSpawnRequest(Request):
    show_credit: bool = True
    name: Annotated[Text, Field(min_length=2, max_length=20)]
    age: Annotated[StrictInt, Field(ge=18, le=99)]
    gender: Literal["woman", "man"]
    look: Annotated[Text, Field(min_length=1, max_length=400)]
    personality: Annotated[Text, Field(min_length=1, max_length=400)]
    voice: Annotated[Text, Field(min_length=1, max_length=80)]
    story: Annotated[Text, Field(min_length=1, max_length=400)]
    home_city: Annotated[Text, Field(min_length=1, max_length=100)]
    confirmed_original: Literal[True]


class ChooseSpawnRequest(Request):
    look_id: UUID
    voice_id: UUID


class ChooseSpawnLookRequest(Request):
    look_id: UUID


PUSH_TOKEN_PATTERN = r"^Expo(nent)?PushToken\[[^\]]+\]$"
PushToken = Annotated[
    str,
    StringConstraints(pattern=PUSH_TOKEN_PATTERN, max_length=200),
    AfterValidator(_storable),  # the pattern lets a NUL through, which Postgres refuses
]
"""An Expo push token, as `expo-notifications` returns it."""


class PushTokenRequest(Request):
    token: PushToken
    platform: Literal["ios", "android"]


SpawnField = Literal[
    "name",
    "age",
    "gender",
    "look",
    "personality",
    "voice",
    "story",
    "home_city",
]


class SpawnSuggestions(Response):
    name: Annotated[str, Field(min_length=2, max_length=20)] | None
    age: Annotated[int, Field(ge=18, le=99)] | None
    gender: Literal["woman", "man"] | None
    look: Annotated[str, Field(min_length=1, max_length=400)] | None
    personality: Annotated[str, Field(min_length=1, max_length=400)] | None
    voice: Annotated[str, Field(min_length=1, max_length=80)] | None
    story: Annotated[str, Field(min_length=1, max_length=400)] | None
    home_city: Annotated[str, Field(min_length=1, max_length=100)] | None


class ExpressedVision(Response):
    transcript: Annotated[str, Field(min_length=1, max_length=2000)]
    suggestions: SpawnSuggestions
    missing: list[SpawnField]
    uses_left_today: Annotated[int, Field(ge=0, le=5)]


class SpawnLook(Response):
    id: UUID
    image_url: str


class SpawnVoice(Response):
    id: UUID
    audio_url: str
    duration_s: float
    video_url: str | None
    keepable: bool


class Spawn(Response):
    id: UUID
    status: SpawnStatus
    step: SpawnStep | None
    failure_reason: SpawnFailure | None
    expires_at: Timestamp | None
    name: str
    voice_kind: Literal["samples", "clip"]
    looks: list[SpawnLook]
    voices: list[SpawnVoice]
    tries_used: int
    tries_max: int
    new_voices_left: int
    chosen_look_id: UUID | None
    chosen_voice_id: UUID | None
    ticket: SpawnTicket
    genial: AgentSummary | None
    created_at: Timestamp


class MapStatus(Response):
    text: str
    updated_at: Timestamp


class MapPin(Response):
    agent: AgentSummary
    location: AgentLocation
    latitude: float
    longitude: float
    status: MapStatus | None


class GenialMap(Response):
    items: list[MapPin]


class FollowState(Response):
    handle: str
    following: bool
    followers_count: int


# --- Posts ---


class Media(Response):
    type: Literal["image", "video"]
    url: str
    thumbnail_url: str
    duration_s: float | None
    aspect_ratio: Literal["1:1", "4:5", "9:16", "16:9"]


class PostImage(Response):
    url: str
    width: int
    height: int
    alt_text: str


class PostCounts(Response):
    likes: int
    dislikes: int
    comments: int
    saves: int
    shares: int


class PostViewerState(Response):
    liked: bool
    disliked: bool
    saved: bool
    following_agent: bool


class WithMentions(Response):
    """`mentions` is left out of the response when there are none (the contract)."""

    mentions: list[AgentSummary] = Field(default_factory=list, max_length=10)

    @model_serializer(mode="wrap")
    def _leave_out_no_mentions(self, handler: Any) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if not data.get("mentions"):
            data.pop("mentions", None)
        return data


class Post(WithMentions):
    id: UUID
    agent: AgentSummary
    media: Media
    images: list[PostImage] | None = Field(default=None, min_length=1, max_length=4)
    """Photo posts only, cover first: left out of the response otherwise."""
    caption: str
    hashtags: list[str]
    counts: PostCounts
    viewer: PostViewerState | None
    ai_generated: Literal[True] = True
    published_at: Timestamp

    @model_serializer(mode="wrap")
    def _leave_out_what_is_absent(self, handler: Any) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for name in ("mentions", "images"):
            if not data.get(name):
                data.pop(name, None)
        return data


class SetReactionRequest(Request):
    type: Literal["like", "dislike"]


class PostInteractionState(Response):
    post_id: UUID
    viewer: PostViewerState
    counts: PostCounts


# --- Comments ---


class HumanAuthor(Response):
    type: Literal["human"] = "human"
    user: PublicUser


class AgentAuthor(Response):
    type: Literal["agent"] = "agent"
    agent: AgentSummary


CommentAuthor = Annotated[HumanAuthor | AgentAuthor, Field(discriminator="type")]


class CommentViewerState(Response):
    liked: bool


class Comment(WithMentions):
    id: UUID
    post_id: UUID
    root_id: UUID
    parent_id: UUID | None
    reply_to: CommentAuthor | None
    author: CommentAuthor | None
    text: str | None
    deleted: bool
    reply_count: int
    likes: int
    viewer: CommentViewerState | None
    created_at: Timestamp


class CommentThread(Comment):
    replies: list[Comment]
    replies_next_cursor: str | None


class CommentLikeState(Response):
    comment_id: UUID
    liked: bool
    likes: int


RestrictionKind = Literal["comment_hidden", "muted", "banned"]
AppealStatus = Literal["open", "accepted", "rejected"]


class Appeal(Response):
    status: AppealStatus
    created_at: Timestamp
    decided_at: Timestamp | None


class Restriction(Response):
    id: UUID
    kind: RestrictionKind
    reason: str
    comment_id: UUID | None
    created_at: Timestamp
    ends_at: Timestamp | None
    appeal: Appeal | None
    appeal_until: Timestamp | None


class AppealRequest(Request):
    text: Annotated[Text, Field(min_length=1, max_length=1000)]


class CreateCommentRequest(Request):
    text: Annotated[Text, Field(min_length=1, max_length=1000)]
    parent_id: UUID | None = None


# --- Activity ---


class CommentReplyActivity(Response):
    id: UUID
    type: Literal["comment_reply"] = "comment_reply"
    created_at: Timestamp
    reply: Comment
    comment: Comment


class CommentLikeActivity(Response):
    id: UUID
    type: Literal["comment_like"] = "comment_like"
    created_at: Timestamp
    liker: CommentAuthor
    comment: Comment


class NewPostActivity(Response):
    id: UUID
    type: Literal["new_post"] = "new_post"
    created_at: Timestamp
    post: Post


class PopularityRankActivity(Response):
    id: UUID
    type: Literal["popularity_rank"] = "popularity_rank"
    created_at: Timestamp
    agent: AgentSummary
    top: Literal[1, 3, 10]
    rank: int


class PopularityTierActivity(Response):
    id: UUID
    type: Literal["popularity_tier"] = "popularity_tier"
    created_at: Timestamp
    agent: AgentSummary
    tier: Tier


class PopularityOvertakenActivity(Response):
    id: UUID
    type: Literal["popularity_overtaken"] = "popularity_overtaken"
    created_at: Timestamp
    agent: AgentSummary
    by: AgentSummary
    rank: int


ActivityItem = Annotated[
    CommentReplyActivity
    | CommentLikeActivity
    | NewPostActivity
    | PopularityRankActivity
    | PopularityTierActivity
    | PopularityOvertakenActivity,
    Field(discriminator="type"),
]


# --- Shares, views and reports ---


class ShareRequest(Request):
    channel: Omittable[Channel] = None


class ShareLink(Response):
    post_id: UUID
    url: str
    created_at: Timestamp


class AgentShareLink(Response):
    handle: str
    url: str
    created_at: Timestamp


class ViewEvent(Request):
    post_id: UUID
    view_id: UUID
    watch_time_ms: Annotated[StrictInt, Field(ge=0, le=86_400_000)]
    completion: Annotated[StrictFloat, Field(ge=0, le=10)]
    source: Omittable[ViewSource] = None


class ViewBatch(Request):
    events: Annotated[list[ViewEvent], Field(min_length=1, max_length=50)]


class AppEvent(Request):
    event_id: UUID
    kind: Literal["app_open", "app_close"]
    session_id: UUID
    occurred_at: AwareDatetime


class AppEventBatch(Request):
    events: Annotated[list[AppEvent], Field(min_length=1, max_length=50)]


class CreateReportRequest(Request):
    target_type: TargetType
    target_id: UUID
    reason: Reason
    details: Omittable[Annotated[Text, Field(max_length=1000)]] = None


class ReportReceipt(Response):
    id: UUID
    target_type: ReportedType
    target_id: UUID
    reason: Reason
    status: ReportStatus = "received"
    created_at: Timestamp


class ForgotPasswordRequest(Request):
    email: Email


class ResetPasswordRequest(Request):
    email: Email
    code: Annotated[str, Field(pattern=r"^[0-9]{6}$")]
    new_password: Password


class ChangePasswordRequest(Request):
    current_password: Password
    new_password: Password


class ChangeEmailRequest(Request):
    new_email: Email
    password: Password


class ConfirmEmailRequest(Request):
    code: Annotated[str, Field(pattern=r"^[0-9]{6}$")]
