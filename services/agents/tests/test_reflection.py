"""ReflectionWorkflow: gathers the last 24h, stores a DailyReflection read by posting."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError
from temporalio.client import Client, WorkflowFailureError
from temporalio.exceptions import ActivityError, ApplicationError

from genai_social.agents.reasoning.llm_output import MAX_OUTPUT_RETRIES
from genai_social.agents.reasoning.ports import BudgetExceeded
from genai_social.agents.reasoning.signals import PRIORITIES
from genai_social.agents.schemas.engagement import AudienceNotes, DailyReflection
from genai_social.agents.schemas.loop import Observation, PostMetrics, Reflection
from genai_social.agents.schemas.memory import OutlineItem, StoryUpdate
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.reflection_workflow import ReflectionWorkflow
from tests.fakes import FakeDeps
from tests.helpers import (
    EMBODIED,
    OTHER_CHARACTER,
    human_comment,
    in_temporal,
    reply_record,
    run,
    setup,
)

DAILY = DailyReflection(
    life_timeline_summary="Hosted a picnic.",
    insights=("short budget recipes get saved the most",),
    what_worked=("price in the hook",),
    what_failed=("long ingredient lists",),
)


def post(topic: str, hours_ago: float) -> PostMetrics:
    return PostMetrics(
        post_id=uuid4(),
        format="video",
        topic=topic,
        published_at=datetime.now(UTC) - timedelta(hours=hours_ago),
        views=100,
        likes=10,
        dislikes=2,
        comments=2,
        saves=5,
        shares=0,
        avg_watch_time_s=4.2,
        completion_rate=0.6,
    )


def reflect(persona: Persona, fakes: FakeDeps) -> DailyReflection:
    result = reflect_or_skip(persona, fakes)
    assert result is not None
    return result


def reflect_or_skip(persona: Persona, fakes: FakeDeps) -> DailyReflection | None:
    async def scenario(client: Client, task_queue: str) -> DailyReflection | None:
        return await client.execute_workflow(
            ReflectionWorkflow.run,
            persona.core.id,
            id=f"reflect-{uuid4()}",
            task_queue=task_queue,
        )

    return in_temporal(fakes, scenario)


def test_reflection_gathers_last_24h_and_is_stored() -> None:
    fakes = setup(OTHER_CHARACTER, DAILY, AudienceNotes(), likes=True)
    wanted = human_comment("more soups please", minutes_ago=60)
    fakes.platform.observation = Observation(
        recent_posts=(post("lentil soup", hours_ago=3), post("old news", hours_ago=72)),
        top_comments=(
            wanted,
            human_comment("ancient comment", minutes_ago=60 * 48),
        ),
        trending_topics=(),
        observed_at=datetime.now(UTC),
    )
    fakes.platform.comments = [wanted]
    fakes.memory.replies.append(reply_record("Glad you liked it!", hours_ago=2))
    fakes.memory.feedback_log.append((datetime.now(UTC), "too salesy"))

    result = reflect(OTHER_CHARACTER, fakes)

    # It keeps the ids of the comments it was made from, to be erased with them.
    expected = DAILY.model_copy(update={"comment_ids": (wanted.comment_id,)})
    assert result == expected
    [(_, stored)] = fakes.memory.reflections
    assert stored == expected
    assert fakes.llm.tiers(DailyReflection) == {"mid"}
    [prompt] = fakes.llm.prompts(DailyReflection)
    for included in ("lentil soup", "too salesy"):
        assert included in prompt
    # What people wrote, and what was answered, is not the genial's day (ADR 0050).
    for excluded in ("old news", "more soups please", "Glad you liked it!"):
        assert excluded not in prompt
    [asked] = fakes.llm.prompts(AudienceNotes)
    assert "more soups please" in asked and "ancient comment" not in asked
    assert f"weigh {PRIORITIES}" in prompt
    assert (
        "'lentil soup' (video): completion 60%, 5 saves, like ratio 83% "
        "(10 likes / 2 dislikes), average watch time 4.2 s" in prompt
    )


def test_embodied_reflection_includes_life_timeline() -> None:
    daily = DAILY.model_copy(update={"life_timeline_summary": "Hosted a picnic."})
    fakes = setup(EMBODIED, daily)
    fakes.memory.events.append("Posted about picnic food: three sandwiches")

    assert reflect(EMBODIED, fakes).life_timeline_summary == "Hosted a picnic."
    assert "three sandwiches" in fakes.llm.prompts(DailyReflection)[0]


NO_TIMELINE = DAILY.model_copy(update={"life_timeline_summary": None})


def test_embodied_rule_is_a_validation_error_only_with_context() -> None:
    data = NO_TIMELINE.model_dump()
    assert DailyReflection.model_validate(data) == NO_TIMELINE  # no context: no rule
    assert (
        DailyReflection.model_validate(data, context={"embodied": False}) == NO_TIMELINE
    )
    with pytest.raises(ValidationError, match="life_timeline_summary is required"):
        DailyReflection.model_validate(data, context={"embodied": True})


def test_missing_timeline_is_fed_back_to_the_model_and_retried() -> None:
    fixed = DAILY.model_copy(update={"life_timeline_summary": "Hosted a picnic."})
    fakes = setup(EMBODIED, NO_TIMELINE, fixed)  # first answer invalid, second valid

    assert reflect(EMBODIED, fakes) == fixed
    first, second = fakes.llm.prompts(DailyReflection)
    assert "failed validation" not in first
    assert "failed validation" in second
    assert "life_timeline_summary is required" in second
    [(_, stored)] = fakes.memory.reflections
    assert stored == fixed


def test_embodied_reflection_fails_non_retryably_after_model_retries() -> None:
    fakes = setup(EMBODIED, NO_TIMELINE)  # every answer lacks the timeline

    with pytest.raises(WorkflowFailureError) as failure:
        reflect(EMBODIED, fakes)

    activity_error = failure.value.cause
    assert isinstance(activity_error, ActivityError)
    assert isinstance(activity_error.cause, ApplicationError)
    assert activity_error.cause.type == "OutputValidationError"
    assert activity_error.cause.non_retryable
    # 1 attempt + MAX_OUTPUT_RETRIES model retries, and no Temporal activity retry.
    assert fakes.llm.count(DailyReflection) == 1 + MAX_OUTPUT_RETRIES
    assert fakes.memory.reflections == []


def test_next_post_reflect_step_reads_latest_daily_reflection() -> None:
    fakes = setup(OTHER_CHARACTER, DAILY, likes=True)
    reflect(OTHER_CHARACTER, fakes)

    run(OTHER_CHARACTER, fakes)  # posting pipeline with the same memory

    [reflect_prompt] = fakes.llm.prompts(Reflection)
    assert "short budget recipes get saved the most" in reflect_prompt
    assert fakes.llm.tiers(Reflection) == {"mid"}


def test_budget_exceeded_skips_the_daily_reflection() -> None:
    fakes = setup(OTHER_CHARACTER, DAILY)
    fakes.llm.errors[DailyReflection] = BudgetExceeded("global daily budget: used up")

    assert reflect_or_skip(OTHER_CHARACTER, fakes) is None
    assert fakes.llm.count(DailyReflection) == 1  # not retried
    assert fakes.memory.reflections == []


def test_a_day_that_cannot_be_remembered_is_retried_then_the_run_goes_on() -> None:
    from dataclasses import replace

    from genai_social.fakes.story import InMemoryStoryStore

    fakes = setup(
        OTHER_CHARACTER, DAILY, StoryUpdate(outline=(OutlineItem(idea="soup"),))
    )
    store = InMemoryStoryStore()
    attempts: list[int] = []

    async def fail(*_: object, **__: object) -> None:
        attempts.append(1)
        raise ConnectionError("database unavailable")

    store.signals_since = fail  # type: ignore[method-assign, assignment]
    fakes.deps = replace(fakes.deps, story=store)

    result = reflect(OTHER_CHARACTER, fakes)

    assert result is not None  # the reflection is stored and returned anyway
    assert len(fakes.memory.reflections) == 1
    # Retried by the policy, not swallowed. The story update doesn't read signals.
    assert len(attempts) == 3
