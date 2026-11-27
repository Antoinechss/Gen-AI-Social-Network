"""Interfaces to external services. Real implementations come later; tests use fakes."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel

from genai_social.agents.schemas.engagement import DailyReflection, ReplyRecord
from genai_social.agents.schemas.loop import (
    Comment,
    GenerationSpec,
    Observation,
    PublishRequest,
)
from genai_social.agents.schemas.persona import Persona


class TransientError(Exception):
    """Raised by clients for failures worth retrying: timeouts, rate limits, 5xx."""


LLMTier = Literal["frontier", "mid", "cheap"]
"""Posting uses frontier, daily reflection mid, engagement cheap."""


class PersonaRepository(Protocol):
    async def get(self, persona_id: UUID) -> Persona: ...

    async def all(self) -> tuple[Persona, ...]: ...


class LLMClient(Protocol):
    """Structured LLM calls: every call returns a validated Pydantic model.

    The model is resolved from (profile, tier) via config/llm_models.toml
    (see genai_social.agents.llm_models), never hard-coded. Implementations must
    validate through `llm_output.validate_with_retries`, passing
    `validation_context` to Pydantic: validation errors go back to the model for
    up to MAX_OUTPUT_RETRIES retries, then OutputValidationError is raised.
    """

    async def generate[T: BaseModel](
        self,
        *,
        profile: str,
        tier: LLMTier,
        system: str,
        prompt: str,
        output_type: type[T],
        validation_context: Mapping[str, object] | None = None,
    ) -> T: ...


class MediaClient(Protocol):
    """Image and video generation backend."""

    async def generate(self, spec: GenerationSpec) -> str:
        """Generate media for the spec and return its storage URI."""
        ...


class MemoryStore(Protocol):
    """Persona memory: what it has posted and what has happened to it."""

    async def recent_topics(self, persona_id: UUID, limit: int) -> tuple[str, ...]: ...

    async def life_events(self, persona_id: UUID) -> tuple[str, ...]: ...

    async def log_life_event(self, persona_id: UUID, event: str) -> None: ...

    async def record_post(self, request: PublishRequest) -> None:
        """Store an approved post; its topic then counts as recently covered."""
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


class PlatformClient(Protocol):
    """The social network's internal API."""

    async def observe(self, persona_id: UUID) -> Observation: ...

    async def submit_for_review(self, request: PublishRequest) -> None: ...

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


@dataclass(frozen=True)
class PipelineDeps:
    """Everything steps need to talk to the outside world."""

    llm: LLMClient
    media: MediaClient
    memory: MemoryStore
    platform: PlatformClient
    personas: PersonaRepository
