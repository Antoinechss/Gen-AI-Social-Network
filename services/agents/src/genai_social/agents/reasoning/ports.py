"""Interfaces to external services. Tests and offline runs use fakes (genai_social.fakes)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel

from genai_social.agents.media_limits import VideoLimits
from genai_social.agents.schemas.drafting import PostCritique, SourcedNotes
from genai_social.agents.schemas.engagement import DailyReflection, ReplyRecord
from genai_social.agents.schemas.loop import (
    Comment,
    CritiqueResult,
    GenerationSpec,
    Observation,
    PublishRequest,
)
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.tools.fetch import PageFetcher


class TransientError(Exception):
    """Raised by clients for failures worth retrying: timeouts, rate limits, 5xx."""


class BudgetExceeded(Exception):
    """A paid call would pass a budget (daily, or weekly for media), so it wasn't
    sent. Not worth retrying: the step that needed it is skipped."""


EMBEDDING_DIMENSIONS = 1536
"""Size of every embedding vector (Embedder output and pgvector columns)."""

DEFAULT_TOPIC_SIMILARITY_THRESHOLD = 0.85
RECENT_TOPICS_WINDOW = 20

Vector = list[float]

LLMTier = Literal["frontier", "mid", "cheap"]
"""Only fact checks, final specs and media critiques use frontier. The rest of posting,
and the daily reflection, use mid; engagement uses cheap."""


@dataclass(frozen=True)
class MediaImage:
    """An image a model can look at."""

    media_type: Literal["image/jpeg", "image/png", "image/webp"]
    data: bytes = field(repr=False)
    max_side: int | None = None
    """No side is longer than this, in pixels, if known. It limits what it can cost."""


class PersonaRepository(Protocol):
    async def get(self, persona_id: UUID) -> Persona: ...

    async def all(self) -> tuple[Persona, ...]: ...


class LLMClient(Protocol):
    """Structured LLM calls: every call returns a validated Pydantic model.

    The model is resolved from (the persona's llm_profile, tier) via
    config/llm_models.toml (see genai_social.agents.llm_models), never hard-coded.
    `persona` and `step` say who pays for the call and label its trace; a paid
    client raises BudgetExceeded instead of passing a budget. Implementations must
    validate through `llm_output.validate_with_retries`, passing
    `validation_context` to Pydantic: validation errors go back to the model for
    up to MAX_OUTPUT_RETRIES retries, then OutputValidationError is raised.
    """

    async def generate[T: BaseModel](
        self,
        *,
        persona: Persona,
        step: str,
        tier: LLMTier,
        system: str,
        prompt: str,
        output_type: type[T],
        validation_context: Mapping[str, object] | None = None,
        images: Sequence[MediaImage] = (),
    ) -> T: ...


class Embedder(Protocol):
    """Text embeddings of size EMBEDDING_DIMENSIONS, one per input text, paid for by
    the persona (a paid embedder raises BudgetExceeded instead of passing a budget)."""

    async def embed(
        self, texts: Sequence[str], *, persona_id: UUID
    ) -> list[Vector]: ...


@dataclass(frozen=True)
class TopicMatch:
    topic: str
    similarity: float
    """Cosine similarity in [-1, 1]; 1 means the same direction."""


class MediaClient(Protocol):
    """Image and video generation backend."""

    async def generate(
        self, spec: GenerationSpec, *, persona: Persona, step: str
    ) -> str:
        """Generate media for the spec, save it in our own storage and return its URI
        there, never the provider's. `persona` pays for it, and its own voice and
        reference files are used. A paid client raises BudgetExceeded instead of
        passing a budget, and never pays twice when an activity is retried."""
        ...

    async def can_narrate(self, persona: Persona) -> bool:
        """Whether a video can be narrated in this persona's own voice. If not, it has
        no narration: never another voice. With a paid provider, creating the voice
        also needs the owner's approval."""
        ...

    async def preview(self, media_uri: str) -> tuple[MediaImage, ...]:
        """The image itself, or frames of the video, for a model to look at. Empty if
        there is nothing to see (placeholders)."""
        ...

    async def references(self, persona: Persona) -> tuple[MediaImage, ...]:
        """An embodied persona's reference images, for a model to compare the media
        with. Empty for other personas, and if there are none (placeholders)."""
        ...


class MemoryStore(Protocol):
    """Persona memory: what it has posted and what has happened to it."""

    async def recent_topics(self, persona_id: UUID, limit: int) -> tuple[str, ...]: ...

    async def similar_topics(
        self,
        persona_id: UUID,
        topic: str,
        threshold: float,
        *,
        recent: int = RECENT_TOPICS_WINDOW,
    ) -> tuple[TopicMatch, ...]:
        """Topics among the persona's `recent` approved posts whose similarity to
        `topic` is >= threshold, most similar first."""
        ...

    async def life_events(self, persona_id: UUID) -> tuple[str, ...]: ...

    async def log_life_event(
        self, persona_id: UUID, event: str, request_id: UUID | None = None
    ) -> None:
        """Append a life event. Idempotent per request_id: a second event for the
        same request is ignored; events without one are always added."""
        ...

    async def record_post(self, request: PublishRequest) -> None:
        """Store a reviewed post; an approved one's topic then counts as recently
        covered. Idempotent per request_id."""
        ...

    async def record_review_feedback(self, persona_id: UUID, feedback: str) -> None: ...

    async def review_feedback(self, persona_id: UUID, limit: int) -> tuple[str, ...]:
        """Most recent review feedback, oldest first."""
        ...

    async def review_feedback_since(
        self, persona_id: UUID, since: datetime
    ) -> tuple[str, ...]: ...

    # --- Engagement ---

    async def engagement_cursor(self, persona_id: UUID) -> datetime | None:
        """created_at of the newest comment already processed, if any."""
        ...

    async def set_engagement_cursor(
        self, persona_id: UUID, cursor: datetime
    ) -> None: ...

    async def replied_comment_ids(
        self, persona_id: UUID, comment_ids: tuple[UUID, ...]
    ) -> frozenset[UUID]:
        """The subset of comment_ids the persona has already replied to."""
        ...

    async def record_reply(self, persona_id: UUID, reply: ReplyRecord) -> None: ...

    async def replies_since(
        self, persona_id: UUID, since: datetime
    ) -> tuple[ReplyRecord, ...]: ...

    # --- Daily reflection ---

    async def store_daily_reflection(
        self, persona_id: UUID, reflection: DailyReflection, at: datetime
    ) -> None: ...

    async def latest_daily_reflection(
        self, persona_id: UUID
    ) -> DailyReflection | None: ...


@dataclass(frozen=True)
class WorkflowRef:
    """The PostWorkflow run waiting for a post's review signal. The run id matters:
    two runs can share a workflow id (schedule triggers in the same second)."""

    workflow_id: str
    run_id: str


@dataclass(frozen=True)
class ReviewContext:
    """What the admin reviewer needs beyond the post itself."""

    workflow: WorkflowRef | None = None
    critique: CritiqueResult | PostCritique | None = None
    """CritiqueResult for posts that were critiqued after their media."""
    spec: GenerationSpec | None = None
    """What the media was generated from, narration included."""
    sources: SourcedNotes | None = None
    """The verified quotes the post was written from; only knowledge posts have any."""


CostOutcome = Literal["published", "rejected", "dropped", "failed"]
"""What became of the post that a run's paid calls were for."""


class CostTagger(Protocol):
    async def tag_outcome(self, run: WorkflowRef, outcome: CostOutcome) -> int:
        """Tag every paid call of a run with its outcome; returns how many there are.
        Idempotent."""
        ...


class PlatformClient(Protocol):
    """The social network's internal API."""

    async def observe(self, persona_id: UUID) -> Observation: ...

    async def capture_metrics(self, at: datetime) -> int:
        """Snapshot every published post's engagement as of `at`; returns how many
        snapshots were written. Idempotent: the same `at` writes nothing twice."""
        ...

    async def prune_metrics(self, at: datetime) -> int:
        """Thin out snapshots that are old as of `at` (hourly after 24 hours, daily
        after 7 days); returns how many were deleted. Idempotent."""
        ...

    async def submit_for_review(
        self, request: PublishRequest, context: ReviewContext | None = None
    ) -> None:
        """Queue the post for admin review, with the run to signal and the critique."""
        ...

    async def publish_post(self, request_id: UUID) -> None:
        """Publish a post submitted for review. Idempotent: publishing it again is a
        no-op; publishing a rejected post is an error."""
        ...

    async def mark_rejected(self, request_id: UUID, reason: str) -> None:
        """Mark a post submitted for review as rejected. Idempotent (the first reason
        is kept); rejecting a published post is an error."""
        ...

    async def comments_since(
        self, persona_id: UUID, since: datetime | None
    ) -> tuple[Comment, ...]:
        """Comments on the persona's own posts created strictly after `since`."""
        ...

    async def publish_reply(
        self, persona_id: UUID, comment_id: UUID, text: str, idempotency_key: str
    ) -> UUID:
        """Publish a reply immediately (no review) and return its id."""
        ...


class MediaSyncResult(BaseModel):
    """What PublicMedia.sync did."""

    published: int = 0
    removed: int = 0
    failed: int = 0
    """Files that couldn't be published or removed: the next sync tries again."""


class PublicMedia(Protocol):
    """What anyone can load: exactly the files of published posts."""

    async def publish(self, media_uri: str) -> None:
        """Make a published post's file public. Does nothing for a URI that isn't
        ours, or that no published post shows. Safe to repeat."""
        ...

    async def withdraw(self, media_uri: str) -> None:
        """Remove a file from public view, unless a published post still shows it.
        Safe to repeat."""
        ...

    async def sync(self) -> MediaSyncResult:
        """Publish what's missing and remove what shouldn't be there."""
        ...


@dataclass(frozen=True)
class PipelineDeps:
    """Everything steps need to talk to the outside world."""

    llm: LLMClient
    media: MediaClient
    memory: MemoryStore
    platform: PlatformClient
    personas: PersonaRepository
    costs: CostTagger
    pages: PageFetcher
    video_limits: VideoLimits
    public_media: PublicMedia
    topic_similarity_threshold: float = DEFAULT_TOPIC_SIMILARITY_THRESHOLD
