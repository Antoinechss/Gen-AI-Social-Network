"""Payloads that cross the Temporal boundary (serialised by the pydantic converter)."""

from typing import Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict

from genai_social.agents.reasoning.context import (
    Drop,
    PipelineContext,
    Rewind,
    StepName,
    need,
)
from genai_social.agents.reasoning.ports import CostOutcome
from genai_social.agents.schemas.engagement import (
    BanterDraft,
    DailyReflection,
    ReplyRecord,
)
from genai_social.agents.schemas.loop import (
    Comment,
    EngagementConfig,
    PostMetrics,
    PublishRequest,
)
from genai_social.agents.schemas.memory import MemoryEvent
from genai_social.agents.schemas.persona import Persona


class StepOutcome(BaseModel):
    """Result of a step activity. Rewind/Drop can't cross the boundary as exceptions
    (they'd be treated as activity failures), so they travel as data and are
    re-raised in the workflow by `unwrap`."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["continue", "rewind", "drop"]
    ctx: PipelineContext
    rewind_to: StepName | None = None
    reason: str | None = None

    @classmethod
    def from_rewind(cls, rewind: Rewind) -> Self:
        return cls(
            kind="rewind", ctx=rewind.ctx, rewind_to=rewind.to, reason=rewind.reason
        )

    @classmethod
    def from_drop(cls, drop: Drop) -> Self:
        return cls(kind="drop", ctx=drop.ctx, reason=drop.reason)

    def unwrap(self) -> PipelineContext:
        match self.kind:
            case "continue":
                return self.ctx
            case "rewind":
                raise Rewind(
                    need(self.rewind_to, "rewind_to"), self.reason or "", self.ctx
                )
            case "drop":
                raise Drop(self.reason or "", self.ctx)


class ReviewDecision(BaseModel):
    """Payload of the `review` signal sent by an admin."""

    model_config = ConfigDict(frozen=True)

    decision: Literal["approved", "rejected"]
    reason: str | None = None


class CanonInput(BaseModel):
    """A published post to take canon from."""

    model_config = ConfigDict(frozen=True)

    persona: Persona
    request: PublishRequest
    narration: str | None = None


class ReviewInput(BaseModel):
    """Input of the on_post_approved / on_post_rejected activities."""

    model_config = ConfigDict(frozen=True)

    persona: Persona
    request: PublishRequest
    reason: str | None = None


class PostStatus(BaseModel):
    """Answer to the `status` query, and the workflow's final result."""

    model_config = ConfigDict(frozen=True)

    step: str | None = None
    retries: int = 0
    outcome: Literal[
        "running", "awaiting_review", "approved", "rejected", "dropped", "failed"
    ] = "running"
    reason: str | None = None


# --- Engagement ---


class FetchCandidatesInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    persona_id: UUID
    limit: int
    window_start: AwareDatetime
    """Start of the rolling 24h window used for the daily cap and duplicate check."""


class EngagementBatch(BaseModel):
    """What one engagement tick works with."""

    model_config = ConfigDict(frozen=True)

    candidates: tuple[Comment, ...]
    newest_seen: AwareDatetime | None
    """Newest created_at among all fetched comments; the next cursor."""
    replies_last_24h: int
    recent_reply_texts: tuple[str, ...]


class FetchBatchesInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    persona_id: UUID
    config: EngagementConfig
    now: AwareDatetime


class Regular(BaseModel):
    """A human the persona knows, as the prompt shows them."""

    model_config = ConfigDict(frozen=True)

    username: str
    relation: str
    summary: str


class PostBatch(BaseModel):
    """The unanswered comments under one post, and how many replies it may get now."""

    model_config = ConfigDict(frozen=True)

    post_id: UUID
    comments: tuple[Comment, ...]
    budget: int


class EngagementPlan(BaseModel):
    """What one v2 engagement tick works with."""

    model_config = ConfigDict(frozen=True)

    batches: tuple[PostBatch, ...]
    regulars: tuple[Regular, ...] = ()
    recent_reply_texts: tuple[str, ...] = ()
    replies_last_24h: int = 0
    budget: int = 0
    """Replies this tick may publish (before the per-post caps)."""
    calls_left: int = 0
    """Reply model calls left today, by the ledger. The workflow counts down from it."""


class PlanBanterInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    persona: Persona
    config: EngagementConfig
    now: AwareDatetime


class BanterPlan(BaseModel):
    """What an agent will comment on, with what it needs to write it."""

    model_config = ConfigDict(frozen=True)

    post_id: UUID
    owner_id: UUID
    owner_handle: str
    caption: str
    reply_to: Comment | None = None
    thread: tuple[Comment, ...] = ()
    """The latest comments under the post, oldest first."""
    other_handle: str
    relation: str | None = None
    """How the persona sees the other agent now, if it knows them."""
    summary: str = ""


class DraftBanterInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    persona: Persona
    plan: BanterPlan


class PublishBanterInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    persona: Persona
    plan: BanterPlan
    draft: BanterDraft
    at: AwareDatetime


class DraftPostRepliesInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    persona: Persona
    batch: PostBatch
    regulars: tuple[Regular, ...] = ()


class MarkPassedInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    persona_id: UUID
    comments: tuple[Comment, ...]
    at: AwareDatetime


class FlagCommentInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    persona_id: UUID
    comment: Comment
    reason: str
    at: AwareDatetime


class DraftRepliesInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    persona: Persona
    candidates: tuple[Comment, ...]
    budget: int


class PublishReplyInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    persona_id: UUID
    comment: Comment
    text: str
    at: AwareDatetime


class CursorInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    persona_id: UUID
    cursor: AwareDatetime


class DroppedReplyInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    comment_id: UUID
    reason: str


class EngagementResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    read: int
    budget: int
    replied_to: tuple[UUID, ...] = ()
    dropped: tuple[DroppedReplyInfo, ...] = ()
    cursor: AwareDatetime | None = None
    skipped: str | None = None
    """Why drafting was skipped (daily budget); the cursor wasn't advanced."""


# --- Costs ---


class TagOutcomeInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    outcome: CostOutcome


# --- Metrics ---


class MetricsInput(BaseModel):
    """For both steps of a metrics run."""

    model_config = ConfigDict(frozen=True)

    at: AwareDatetime


class MetricsResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    captured_at: AwareDatetime
    snapshots: int
    """Snapshots written."""
    pruned: int
    """Old snapshots deleted. Like `snapshots`, this only counts the last attempt: 0 if
    an attempt failed after it had committed."""


# --- Daily reflection ---


class GatherDayInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    persona: Persona
    since: AwareDatetime


class DayDigest(BaseModel):
    """Everything that happened to the persona in the last 24h."""

    model_config = ConfigDict(frozen=True)

    since: AwareDatetime
    posts: tuple[PostMetrics, ...]
    top_comments: tuple[Comment, ...]
    review_feedback: tuple[str, ...]
    replies: tuple[ReplyRecord, ...]
    life_events: tuple[str, ...] = ()
    """Embodied personas only."""
    new_comments: tuple[Comment, ...] = ()
    """Every new human comment on the persona's posts (capped), not only the top ones."""
    events: tuple[MemoryEvent, ...] = ()
    """What the memory recorded in the period."""


class DraftReflectionInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    persona: Persona
    digest: DayDigest


class RememberDayInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    persona_id: UUID
    reflection: DailyReflection
    comments: tuple[Comment, ...]
    event_ids: tuple[UUID, ...] = ()
    at: AwareDatetime
    persona: Persona | None = None
    """None in runs recorded before it was sent."""


class UpdateStoryInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    persona: Persona
    at: AwareDatetime


class CompressWeekInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    persona: Persona
    at: AwareDatetime


class StoreReflectionInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    persona_id: UUID
    reflection: DailyReflection
    at: AwareDatetime
