"""In-memory fakes for the pipeline ports. No network, fully scripted."""

import asyncio
from collections.abc import Iterable
from uuid import UUID

from pydantic import BaseModel

from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.schemas.loop import GenerationSpec, Observation, PublishRequest
from genai_social.agents.schemas.persona import Persona


class FakeLLM:
    """Returns scripted responses per output type, in order; the last one repeats."""

    def __init__(self, responses: Iterable[BaseModel]) -> None:
        self.responses: dict[type[BaseModel], list[BaseModel]] = {}
        for response in responses:
            self.responses.setdefault(type(response), []).append(response)
        self.calls: list[tuple[type[BaseModel], str]] = []

    def script(self, *responses: BaseModel) -> None:
        """Replace the queue for each given response's type."""
        for output_type in {type(r) for r in responses}:
            self.responses[output_type] = [
                r for r in responses if type(r) is output_type
            ]

    def count(self, output_type: type[BaseModel]) -> int:
        return sum(1 for called, _ in self.calls if called is output_type)

    async def generate[T: BaseModel](
        self, *, system: str, prompt: str, output_type: type[T]
    ) -> T:
        self.calls.append((output_type, prompt))
        queue = self.responses.get(output_type)
        if not queue:
            raise AssertionError(f"no scripted response for {output_type.__name__}")
        response = queue.pop(0) if len(queue) > 1 else queue[0]
        assert isinstance(response, output_type)
        return response


class FakeMedia:
    """Optionally slow (`delay` seconds) or failing (`errors`, raised in order)."""

    def __init__(self, delay: float = 0, errors: Iterable[Exception] = ()) -> None:
        self.specs: list[GenerationSpec] = []
        self.delay = delay
        self.errors = list(errors)

    async def generate(self, spec: GenerationSpec) -> str:
        self.specs.append(spec)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.errors:
            raise self.errors.pop(0)
        extension = "mp4" if spec.media_type == "video" else "png"
        return f"fake://media/{len(self.specs)}.{extension}"


class FakeMemory:
    def __init__(self, topics: Iterable[str] = (), events: Iterable[str] = ()) -> None:
        self.topics = list(topics)
        self.events = list(events)
        self.posts: list[PublishRequest] = []
        self.feedback: list[str] = []

    async def recent_topics(self, persona_id: UUID, limit: int) -> tuple[str, ...]:
        return tuple(self.topics[-limit:])

    async def life_events(self, persona_id: UUID) -> tuple[str, ...]:
        return tuple(self.events)

    async def log_life_event(self, persona_id: UUID, event: str) -> None:
        self.events.append(event)

    async def record_post(self, request: PublishRequest) -> None:
        self.posts.append(request)
        self.topics.append(request.plan.topic)

    async def record_review_feedback(self, persona_id: UUID, feedback: str) -> None:
        self.feedback.append(feedback)

    async def review_feedback(self, persona_id: UUID, limit: int) -> tuple[str, ...]:
        return tuple(self.feedback[-limit:])


class FakePlatform:
    def __init__(self, observation: Observation) -> None:
        self.observation = observation
        self.submitted: list[PublishRequest] = []

    async def observe(self, persona_id: UUID) -> Observation:
        return self.observation

    async def submit_for_review(self, request: PublishRequest) -> None:
        self.submitted.append(request)


class FakePersonas:
    def __init__(self, *personas: Persona) -> None:
        self.personas = {persona.core.id: persona for persona in personas}

    async def get(self, persona_id: UUID) -> Persona:
        return self.personas[persona_id]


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
