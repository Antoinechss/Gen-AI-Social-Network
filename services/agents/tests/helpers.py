"""Shared builders for pipeline, hook and workflow tests."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.testing import WorkflowEnvironment

from genai_social.agents.reasoning.context import (
    PipelineContext,
    PipelineResult,
)
from genai_social.agents.reasoning.pipeline import (
    build_pipeline,
    run_pipeline,
)
from genai_social.agents.schemas.engagement import ReplyRecord
from genai_social.agents.schemas.loop import (
    Comment,
    CritiqueResult,
    Fact,
    GenerationSpec,
    Observation,
    PostPlan,
    Reflection,
    ResearchNotes,
    Verdict,
)
from genai_social.agents.schemas.persona import Cadence, Persona
from genai_social.agents.workflows.schedules import schedule_ids
from genai_social.agents.workflows.worker import build_worker
from tests.factories import (
    KNOWLEDGE,
    VOICE,
    embodied_module,
    faceless_module,
    make_persona,
    partial_module,
)
from tests.fakes import FakeDeps, FakeLLM, FakeMedia, FakeMemory
from tests.timing import wait_until

POST_ID = uuid4()

SCORES = {"quality": 0.8, "persona_fit": 0.9, "plan_adherence": 0.8}

OBSERVATION = Observation(
    recent_posts=(),
    top_comments=(),
    trending_topics=("air fryer",),
    observed_at=datetime(2026, 11, 27, tzinfo=UTC),
)
REFLECTION = Reflection(insights=("budget angles perform best",))
RESEARCH = ResearchNotes(
    facts=(Fact(claim="Lentils have ~9g protein per 100g", source="usda_fooddata"),)
)
PASS = Verdict(passed=True)


def plan(topic: str = "meal prep") -> PostPlan:
    return PostPlan(
        format="video",
        topic=topic,
        angle="five lunches under 20 euros",
        hook="A week of lunches for less than one takeaway.",
        caption_draft="Five lunches, one hour, under 20 euros.",
        hashtags=("#mealprep",),
        rationale="Budget content performed best.",
    )


def spec(**overrides: Any) -> GenerationSpec:
    data: dict[str, Any] = {
        "media_type": "video",
        "prompt": "top-down shot of lunch boxes being filled",
        "duration_s": 15,
        "voice": {**VOICE, "voice_id": "llm-picked-voice"},
        "narration_script": "Here's a week of lunches.",
    }
    return GenerationSpec.model_validate(data | overrides)


def critique(action: str) -> CritiqueResult:
    passed = action == "publish"
    issues = () if passed else (f"needs {action}",)
    return CritiqueResult.model_validate(
        {"passed": passed, "scores": SCORES, "issues": issues, "action": action}
    )


def fail(issue: str) -> Verdict:
    return Verdict(passed=False, issues=(issue,))


def setup(
    persona: Persona,
    *responses: Any,
    memory: FakeMemory | None = None,
    media: FakeMedia | None = None,
) -> FakeDeps:
    """Fakes with a passing default script; `responses` override per output type."""
    llm = FakeLLM([REFLECTION, plan(), spec(), critique("publish"), RESEARCH, PASS])
    llm.script(*responses)
    return FakeDeps(llm, OBSERVATION, memory or FakeMemory(), persona, media)


def run(persona: Persona, fakes: FakeDeps) -> PipelineResult:
    steps = build_pipeline(persona, fakes.deps)
    return asyncio.run(run_pipeline(steps, PipelineContext(persona=persona)))


EMBODIED = make_persona(embodied_module())
PARTIAL = make_persona(partial_module(), content_mode="creative")
FACELESS = make_persona(faceless_module())
FACELESS_KNOWLEDGE = make_persona(
    faceless_module(), content_mode="knowledge", knowledge=KNOWLEDGE
)
EMBODIED_KNOWLEDGE = make_persona(
    embodied_module(), content_mode="knowledge", knowledge=KNOWLEDGE
)


# --- Engagement / Temporal helpers ---


def human_comment(
    text: str = "Love this!",
    likes: int = 0,
    minutes_ago: float = 10,
    agent: bool = False,
) -> Comment:
    return Comment(
        comment_id=uuid4(),
        post_id=POST_ID,
        author_handle="some_agent" if agent else "hungry_human",
        author_is_agent=agent,
        text=text,
        likes=likes,
        created_at=datetime.now(UTC) - timedelta(minutes=minutes_ago),
    )


def reply_record(text: str = "Thanks!", hours_ago: float = 1) -> ReplyRecord:
    return ReplyRecord(
        reply_id=uuid4(),
        comment_id=uuid4(),
        post_id=POST_ID,
        text=text,
        replied_at=datetime.now(UTC) - timedelta(hours=hours_ago),
    )


def in_temporal[T](
    fakes: FakeDeps, scenario: Callable[[Client, str], Awaitable[T]]
) -> T:
    """Run `scenario(client, task_queue)` on a time-skipping server with a worker."""

    async def main() -> T:
        env = await WorkflowEnvironment.start_time_skipping(
            data_converter=pydantic_data_converter
        )
        async with env:
            task_queue = f"agents-test-{uuid4()}"
            async with build_worker(env.client, fakes.deps, task_queue=task_queue):
                return await scenario(env.client, task_queue)

    return asyncio.run(main())


# --- Schedules / dev server helpers ---


def persona_with(
    handle: str = "nova_chef",
    window: tuple[int, int] = (8, 20),
    posts: int = 3,
    status: str = "active",
) -> Persona:
    core = FACELESS.core.model_copy(
        update={
            "handle": handle,
            "status": status,
            "posting_cadence": Cadence(posts_per_day=posts, active_hours_utc=window),
        }
    )
    return FACELESS.model_copy(update={"core": core})


def on_dev_server(scenario: Callable[[Client], Awaitable[Any]]) -> Any:
    async def main() -> Any:
        env = await WorkflowEnvironment.start_local(
            data_converter=pydantic_data_converter
        )
        async with env:
            return await scenario(env.client)

    return asyncio.run(main())


async def paused_states(client: Client, handle: str) -> list[bool]:
    return [
        (await client.get_schedule_handle(i).describe()).schedule.state.paused
        for i in schedule_ids(handle)
    ]


async def wait_listed(client: Client, ids: set[str]) -> None:
    """Schedule listing goes through visibility, which is eventually consistent,
    so there's no event to wait on: poll with a generous, scalable timeout."""

    async def all_listed() -> bool:
        return ids <= {s.id async for s in await client.list_schedules()}

    await wait_until(all_listed, f"schedules to be listed: {sorted(ids)}")
