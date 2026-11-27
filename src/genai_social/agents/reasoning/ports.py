"""Interfaces to external services. Real implementations come later; tests use fakes."""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel

from genai_social.agents.schemas.loop import GenerationSpec, Observation, PublishRequest
from genai_social.agents.schemas.persona import Persona


class TransientError(Exception):
    """Raised by clients for failures worth retrying: timeouts, rate limits, 5xx."""


class PersonaRepository(Protocol):
    async def get(self, persona_id: UUID) -> Persona: ...


class LLMClient(Protocol):
    """Structured LLM calls: every call returns a validated Pydantic model."""

    async def generate[T: BaseModel](
        self, *, system: str, prompt: str, output_type: type[T]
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


class PlatformClient(Protocol):
    """The social network's internal API."""

    async def observe(self, persona_id: UUID) -> Observation: ...

    async def submit_for_review(self, request: PublishRequest) -> None: ...


@dataclass(frozen=True)
class PipelineDeps:
    """Everything steps need to talk to the outside world."""

    llm: LLMClient
    media: MediaClient
    memory: MemoryStore
    platform: PlatformClient
    personas: PersonaRepository
