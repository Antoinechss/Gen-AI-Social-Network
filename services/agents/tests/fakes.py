"""In-memory fakes for the pipeline ports. No network, fully scripted."""

import asyncio
import hashlib
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel

from genai_social.agents.reasoning.llm_output import validate_with_retries
from genai_social.agents.reasoning.ports import (
    EMBEDDING_DIMENSIONS,
    RECENT_TOPICS_WINDOW,
    LLMTier,
    PipelineDeps,
    TopicMatch,
)
from genai_social.agents.schemas.engagement import DailyReflection, ReplyRecord
from genai_social.agents.schemas.loop import (
    Comment,
    GenerationSpec,
    Observation,
    PublishRequest,
)
from genai_social.agents.schemas.persona import Persona


@dataclass(frozen=True)
class LLMCall:
    output_type: type[BaseModel]
    prompt: str
    profile: str
    tier: LLMTier


class FakeLLM:
    """Returns scripted responses per output type, in order; the last one repeats."""

    def __init__(self, responses: Iterable[BaseModel]) -> None:
        self.responses: dict[type[BaseModel], list[BaseModel]] = {}
        for response in responses:
            self.responses.setdefault(type(response), []).append(response)
        self.calls: list[LLMCall] = []

    def script(self, *responses: BaseModel) -> None:
        """Replace the queue for each given response's type."""
        for output_type in {type(r) for r in responses}:
            self.responses[output_type] = [
                r for r in responses if type(r) is output_type
            ]

    def count(self, output_type: type[BaseModel]) -> int:
        return len(self.prompts(output_type))

    def prompts(self, output_type: type[BaseModel]) -> list[str]:
        return [c.prompt for c in self.calls if c.output_type is output_type]

    def tiers(self, output_type: type[BaseModel]) -> set[LLMTier]:
        return {c.tier for c in self.calls if c.output_type is output_type}

    async def generate[T: BaseModel](
        self,
        *,
        profile: str,
        tier: LLMTier,
        system: str,
        prompt: str,
        output_type: type[T],
        validation_context: Mapping[str, object] | None = None,
    ) -> T:
        """Each scripted response is one model attempt, validated (with context) the
        way a real client must: invalid answers are fed back and retried."""

        async def complete(attempt_prompt: str) -> dict[str, Any]:
            self.calls.append(LLMCall(output_type, attempt_prompt, profile, tier))
            queue = self.responses.get(output_type)
            if not queue:
                raise AssertionError(f"no scripted response for {output_type.__name__}")
            response = queue.pop(0) if len(queue) > 1 else queue[0]
            return response.model_dump()

        return await validate_with_retries(
            complete, prompt, output_type, validation_context
        )


class FakeEmbedder:
    """Deterministic bag-of-words embedding: each distinct lowercase word maps to one
    dimension (via sha256), and the vector is L2-normalised. So texts with the same
    words have similarity 1, disjoint words 0, and e.g. "meal prep" vs
    "weekly meal prep" = 2/sqrt(6) = 0.816."""

    def __init__(self, dimensions: int = EMBEDDING_DIMENSIONS) -> None:
        self.dimensions = dimensions
        self.calls: list[list[str]] = []

    def vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for word in set(re.findall(r"\w+", text.casefold())):
            index = (
                int.from_bytes(hashlib.sha256(word.encode()).digest()[:8])
                % self.dimensions
            )
            vector[index] = 1.0
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [self.vector(text) for text in texts]


class FakeMedia:
    """Optionally blocked until `gate` is set, or failing (`errors`, raised in order)."""

    def __init__(
        self, gate: asyncio.Event | None = None, errors: Iterable[Exception] = ()
    ) -> None:
        self.specs: list[GenerationSpec] = []
        self.gate = gate
        self.errors = list(errors)

    async def generate(self, spec: GenerationSpec) -> str:
        self.specs.append(spec)
        if self.gate is not None:
            await self.gate.wait()
        if self.errors:
            raise self.errors.pop(0)
        extension = "mp4" if spec.media_type == "video" else "png"
        return f"fake://media/{len(self.specs)}.{extension}"


class FakeMemory:
    def __init__(
        self,
        topics: Iterable[str] = (),
        events: Iterable[str] = (),
        replies: Iterable[ReplyRecord] = (),
    ) -> None:
        self.topics = list(topics)
        self.events = list(events)
        self.posts: list[PublishRequest] = []
        self.feedback_log: list[tuple[datetime, str]] = []
        self.replies = list(replies)
        self.cursor: datetime | None = None
        self.reflections: list[tuple[datetime, DailyReflection]] = []

    @property
    def feedback(self) -> list[str]:
        return [text for _, text in self.feedback_log]

    async def recent_topics(self, persona_id: UUID, limit: int) -> tuple[str, ...]:
        return tuple(self.topics[-limit:])

    async def similar_topics(
        self,
        persona_id: UUID,
        topic: str,
        threshold: float,
        *,
        recent: int = RECENT_TOPICS_WINDOW,
    ) -> tuple[TopicMatch, ...]:
        """Fake similarity: 1.0 for a case/whitespace-insensitive exact match, else 0."""
        wanted = " ".join(topic.casefold().split())
        return tuple(
            TopicMatch(t, 1.0)
            for t in self.topics[-recent:]
            if " ".join(t.casefold().split()) == wanted and threshold <= 1.0
        )

    async def life_events(self, persona_id: UUID) -> tuple[str, ...]:
        return tuple(self.events)

    async def log_life_event(self, persona_id: UUID, event: str) -> None:
        self.events.append(event)

    async def record_post(self, request: PublishRequest) -> None:
        self.posts.append(request)
        self.topics.append(request.plan.topic)

    async def record_review_feedback(self, persona_id: UUID, feedback: str) -> None:
        self.feedback_log.append((datetime.now(UTC), feedback))

    async def review_feedback(self, persona_id: UUID, limit: int) -> tuple[str, ...]:
        return tuple(self.feedback[-limit:])

    async def review_feedback_since(
        self, persona_id: UUID, since: datetime
    ) -> tuple[str, ...]:
        return tuple(text for at, text in self.feedback_log if at >= since)

    async def engagement_cursor(self, persona_id: UUID) -> datetime | None:
        return self.cursor

    async def set_engagement_cursor(self, persona_id: UUID, cursor: datetime) -> None:
        self.cursor = cursor

    async def replied_comment_ids(
        self, persona_id: UUID, comment_ids: tuple[UUID, ...]
    ) -> frozenset[UUID]:
        replied = {r.comment_id for r in self.replies}
        return frozenset(c for c in comment_ids if c in replied)

    async def record_reply(self, persona_id: UUID, reply: ReplyRecord) -> None:
        self.replies.append(reply)

    async def replies_since(
        self, persona_id: UUID, since: datetime
    ) -> tuple[ReplyRecord, ...]:
        return tuple(r for r in self.replies if r.replied_at >= since)

    async def store_daily_reflection(
        self, persona_id: UUID, reflection: DailyReflection, at: datetime
    ) -> None:
        self.reflections.append((at, reflection))

    async def latest_daily_reflection(self, persona_id: UUID) -> DailyReflection | None:
        return (
            max(self.reflections, key=lambda r: r[0])[1] if self.reflections else None
        )


@dataclass(frozen=True)
class PublishedReply:
    reply_id: UUID
    comment_id: UUID
    text: str
    idempotency_key: str


class FakePlatform:
    def __init__(
        self, observation: Observation, comments: Iterable[Comment] = ()
    ) -> None:
        self.observation = observation
        self.comments = list(comments)
        self.submitted: list[PublishRequest] = []
        self.submitted_event = asyncio.Event()
        """Set once a post is submitted for review (wait on it instead of sleeping)."""
        self.published_replies: list[PublishedReply] = []
        self.comment_queries: list[datetime | None] = []

    async def observe(self, persona_id: UUID) -> Observation:
        return self.observation

    async def submit_for_review(self, request: PublishRequest) -> None:
        self.submitted.append(request)
        self.submitted_event.set()

    async def comments_since(
        self, persona_id: UUID, since: datetime | None
    ) -> tuple[Comment, ...]:
        self.comment_queries.append(since)
        return tuple(c for c in self.comments if since is None or c.created_at > since)

    async def publish_reply(
        self, persona_id: UUID, comment_id: UUID, text: str, idempotency_key: str
    ) -> UUID:
        reply = PublishedReply(uuid4(), comment_id, text, idempotency_key)
        self.published_replies.append(reply)
        return reply.reply_id


class FakePersonas:
    def __init__(self, *personas: Persona) -> None:
        self.personas = {persona.core.id: persona for persona in personas}

    async def get(self, persona_id: UUID) -> Persona:
        return self.personas[persona_id]

    async def all(self) -> tuple[Persona, ...]:
        return tuple(self.personas.values())


class FakeDeps:
    """Holds the concrete fakes so tests can inspect them, plus the PipelineDeps view."""

    def __init__(
        self,
        llm: FakeLLM,
        observation: Observation,
        memory: FakeMemory,
        persona: Persona,
        media: FakeMedia | None = None,
    ) -> None:
        self.llm = llm
        self.media = media or FakeMedia()
        self.memory = memory
        self.platform = FakePlatform(observation)
        self.personas = FakePersonas(persona)
        self.deps = PipelineDeps(
            llm=self.llm,
            media=self.media,
            memory=self.memory,
            platform=self.platform,
            personas=self.personas,
        )
