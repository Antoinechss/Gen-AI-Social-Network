"""In-memory fakes for the pipeline ports. No network, fully scripted."""

from collections.abc import Iterable
from uuid import UUID

from pydantic import BaseModel

from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.schemas.loop import GenerationSpec, Observation, PublishRequest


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
    def __init__(self) -> None:
        self.specs: list[GenerationSpec] = []

    async def generate(self, spec: GenerationSpec) -> str:
        self.specs.append(spec)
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


class FakeDeps:
    """Holds the concrete fakes so tests can inspect them, plus the PipelineDeps view."""

    def __init__(
        self, llm: FakeLLM, observation: Observation, memory: FakeMemory
    ) -> None:
        self.llm = llm
        self.media = FakeMedia()
        self.memory = memory
        self.platform = FakePlatform(observation)
        self.deps = PipelineDeps(
            llm=self.llm, media=self.media, memory=self.memory, platform=self.platform
        )
