"""PostWorkflow end to end on Temporal's time-skipping test server, with fake ports."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, Literal
from uuid import uuid4

import pytest
from pydantic import BaseModel
from temporalio.client import (
    WorkflowExecutionStatus,
    WorkflowFailureError,
    WorkflowHandle,
)
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.exceptions import ActivityError, ApplicationError
from temporalio.testing import WorkflowEnvironment

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import BudgetExceeded, WorkflowRef
from genai_social.agents.schemas.drafting import TextCritique, VisualSpec
from genai_social.agents.schemas.loop import PostPlan
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.models import PostStatus, ReviewDecision
from genai_social.agents.workflows.post_workflow import PostWorkflow
from genai_social.agents.workflows.worker import build_worker
from tests.fakes import FakeDeps
from tests.helpers import (
    EMBODIED,
    IMAGE,
    OTHER_CHARACTER,
    OTHER_KNOWLEDGE,
    character_inspection,
    fact_check,
    setup,
    text_critique,
)
from tests.timing import wait_for_event, wait_until

Handle = WorkflowHandle[PostWorkflow, PostStatus]
Scenario = Callable[[Handle, FakeDeps], Awaitable[Any]]


def run_workflow(persona: Persona, fakes: FakeDeps, scenario: Scenario) -> Any:
    """Start a worker and a PostWorkflow for `persona`, then run `scenario` against it."""

    async def main() -> Any:
        env = await WorkflowEnvironment.start_time_skipping(
            data_converter=pydantic_data_converter
        )
        async with env:
            task_queue = f"agents-test-{uuid4()}"
            async with build_worker(env.client, fakes.deps, task_queue=task_queue):
                handle = await env.client.start_workflow(
                    PostWorkflow.run,
                    persona.core.id,
                    id=f"post-{uuid4()}",
                    task_queue=task_queue,
                )
                return await scenario(handle, fakes)

    return asyncio.run(main())


async def wait_for_outcome(handle: Handle, outcome: str) -> PostStatus:
    """Wait for the status query to report `outcome` (time isn't skipped meanwhile)."""
    last = PostStatus()

    async def reached() -> bool:
        nonlocal last
        last = await handle.query(PostWorkflow.status)
        return last.outcome == outcome

    try:
        await wait_until(reached, f"workflow outcome {outcome!r}")
    except AssertionError as exc:
        raise AssertionError(f"{exc}; last status: {last}") from None
    return last


async def wait_for_review(handle: Handle, fakes: FakeDeps) -> PostStatus:
    """Event-driven until the post is submitted, then a short status wait."""
    await wait_for_event(fakes.platform.submitted_event, "submission for review")
    return await wait_for_outcome(handle, "awaiting_review")


def review_then_result(decision: ReviewDecision) -> Scenario:
    async def scenario(
        handle: Handle, fakes: FakeDeps
    ) -> tuple[PostStatus, PostStatus]:
        waiting = await wait_for_review(handle, fakes)
        await handle.signal(PostWorkflow.review, decision)
        return waiting, await handle.result()

    return scenario


async def result(handle: Handle, _: FakeDeps) -> PostStatus:
    return await handle.result()


# --- Review outcomes ---


def test_happy_path_and_approval() -> None:
    fakes = setup(EMBODIED)
    waiting, final = run_workflow(
        EMBODIED, fakes, review_then_result(ReviewDecision(decision="approved"))
    )

    assert waiting == PostStatus(
        step="AwaitingReview", retries=0, outcome="awaiting_review"
    )
    assert final.outcome == "approved"
    [submitted] = fakes.platform.submitted
    assert submitted.status == "pending_review"
    [stored] = fakes.memory.posts
    assert stored.status == "approved"
    assert stored.request_id is not None
    assert stored.request_id == submitted.request_id  # generated once, in the activity
    assert fakes.memory.events == [
        "Posted about meal prep: five lunches under 20 euros"
    ]


def test_rejection_records_feedback() -> None:
    fakes = setup(OTHER_CHARACTER)
    _, final = run_workflow(
        OTHER_CHARACTER,
        fakes,
        review_then_result(ReviewDecision(decision="rejected", reason="too salesy")),
    )

    assert final.outcome == "rejected"
    assert final.reason == "too salesy"
    assert fakes.memory.posts == []
    assert fakes.memory.feedback == [
        "Post on 'meal prep' (five lunches under 20 euros) was rejected: too salesy"
    ]


def test_review_timeout_rejects_as_expired() -> None:
    fakes = setup(OTHER_CHARACTER)
    final = run_workflow(
        OTHER_CHARACTER, fakes, result
    )  # time skips past the 72h timer

    assert final.outcome == "rejected"
    assert final.reason == "expired"
    assert fakes.memory.feedback[-1].endswith("was rejected: expired")
    assert fakes.memory.posts == []


# --- Retry paths ---


def test_regenerate_reruns_generate_activity() -> None:
    fakes = setup(
        OTHER_CHARACTER, character_inspection("regenerate"), character_inspection()
    )
    fakes.media.previews = (IMAGE,)
    waiting, final = run_workflow(
        OTHER_CHARACTER, fakes, review_then_result(ReviewDecision(decision="approved"))
    )

    assert waiting.retries == 1
    assert final.outcome == "approved"
    assert len(fakes.media.specs) == 2
    assert fakes.llm.count(PostPlan) == 1
    assert fakes.platform.submitted[0].media_uri == "fake://media/2.mp4"


def test_replan_reruns_from_plan_activity() -> None:
    fakes = setup(OTHER_CHARACTER, text_critique("replan"), text_critique())
    waiting, _ = run_workflow(
        OTHER_CHARACTER, fakes, review_then_result(ReviewDecision(decision="approved"))
    )

    assert waiting.retries == 1
    assert fakes.llm.count(PostPlan) == 2
    assert fakes.llm.count(VisualSpec) == 2
    assert len(fakes.media.specs) == 1  # no media for the rejected plan


def test_drop_after_max_retries() -> None:
    fakes = setup(OTHER_CHARACTER, character_inspection("regenerate"))
    fakes.media.previews = (IMAGE,)
    final = run_workflow(OTHER_CHARACTER, fakes, result)

    assert final.outcome == "dropped"
    assert final.retries == 2
    assert final.reason is not None and "max retries (2) reached" in final.reason
    assert fakes.platform.submitted == []
    assert fakes.memory.posts == [] and fakes.memory.feedback == []


def test_step_failed_is_not_retried() -> None:
    fakes = setup(OTHER_CHARACTER)
    fakes.llm.errors[VisualSpec] = StepFailed("the model refused")

    async def scenario(handle: Handle, _: FakeDeps) -> PostStatus:
        with pytest.raises(WorkflowFailureError) as failure:
            await handle.result()
        activity_error = failure.value.cause
        assert isinstance(activity_error, ActivityError)
        app_error = activity_error.cause
        assert isinstance(app_error, ApplicationError)
        assert app_error.type == "StepFailed"
        assert app_error.non_retryable
        return await handle.query(PostWorkflow.status)

    status = run_workflow(OTHER_CHARACTER, fakes, scenario)

    assert status.outcome == "failed"
    assert status.step == "WriteSpec"
    assert fakes.llm.count(VisualSpec) == 1  # one attempt, no activity retry
    assert fakes.media.specs == []


@pytest.mark.parametrize(
    ("persona", "output_type", "step"),
    [
        (OTHER_CHARACTER, PostPlan, "Plan"),
        (OTHER_CHARACTER, TextCritique, "TextCritique"),
    ],
    ids=["plan", "critique"],
)
def test_budget_exceeded_skips_the_step_and_drops_the_post(
    persona: Persona, output_type: type[BaseModel], step: str
) -> None:
    fakes = setup(persona)
    fakes.llm.errors[output_type] = BudgetExceeded("global daily budget: used up")
    final = run_workflow(persona, fakes, result)

    assert (final.outcome, final.step) == ("dropped", step)
    assert final.reason == f"{step} skipped: global daily budget: used up"
    assert fakes.llm.count(output_type) == 1  # not retried
    assert fakes.platform.submitted == []  # never submitted without its critique


def test_failed_fact_checks_cost_no_media_and_no_spec() -> None:
    fakes = setup(OTHER_KNOWLEDGE, fact_check("not in the quotes"), fact_check())
    waiting, final = run_workflow(
        OTHER_KNOWLEDGE,
        fakes,
        review_then_result(ReviewDecision(decision="approved")),
    )
    assert (waiting.retries, final.outcome) == (1, "approved")
    assert (fakes.llm.count(PostPlan), fakes.llm.count(VisualSpec)) == (1, 1)
    assert len(fakes.media.specs) == 1


def test_a_topic_whose_pages_cannot_be_fetched_is_never_posted() -> None:
    fakes = setup(OTHER_KNOWLEDGE)
    fakes.pages.fail_all = "HTTP 503"
    final = run_workflow(OTHER_KNOWLEDGE, fakes, result)
    assert final.outcome == "dropped"
    assert final.reason is not None and "no page could be fetched" in final.reason
    assert fakes.media.specs == [] and fakes.platform.submitted == []


# --- Cost outcomes ---


@pytest.mark.parametrize(
    ("decision", "outcome"), [("approved", "published"), ("rejected", "rejected")]
)
def test_costs_are_tagged_once_the_post_is_reviewed(
    decision: Literal["approved", "rejected"], outcome: str
) -> None:
    fakes = setup(OTHER_CHARACTER)

    async def scenario(handle: Handle, fakes: FakeDeps) -> WorkflowRef:
        await wait_for_review(handle, fakes)
        assert fakes.costs.tagged == []  # not known yet
        await handle.signal(
            PostWorkflow.review, ReviewDecision(decision=decision, reason="why")
        )
        await handle.result()
        return await run_of(handle)

    run = run_workflow(OTHER_CHARACTER, fakes, scenario)
    assert fakes.costs.tagged == [(run, outcome)]


async def run_of(handle: Handle) -> WorkflowRef:
    description = await handle.describe()
    return WorkflowRef(description.id, description.run_id)


async def failure_then_run(handle: Handle, _: FakeDeps) -> WorkflowRef:
    with pytest.raises(WorkflowFailureError):
        await handle.result()
    return await run_of(handle)


async def result_then_run(handle: Handle, _: FakeDeps) -> WorkflowRef:
    await handle.result()
    return await run_of(handle)


def test_costs_of_an_expired_review_are_rejected() -> None:
    fakes = setup(OTHER_CHARACTER)
    run = run_workflow(OTHER_CHARACTER, fakes, result_then_run)
    assert fakes.costs.tagged == [(run, "rejected")]


def test_costs_of_a_post_dropped_by_the_pipeline_or_a_budget_are_dropped() -> None:
    by_pipeline = setup(OTHER_CHARACTER, text_critique("rewrite"))
    by_budget = setup(OTHER_CHARACTER)
    by_budget.llm.errors[PostPlan] = BudgetExceeded("used up")
    for fakes in (by_pipeline, by_budget):
        run = run_workflow(OTHER_CHARACTER, fakes, result_then_run)
        assert fakes.costs.tagged == [(run, "dropped")]


def test_costs_of_a_failed_run_are_failed() -> None:
    fakes = setup(OTHER_CHARACTER)
    fakes.llm.errors[PostPlan] = StepFailed("the model refused")
    run = run_workflow(OTHER_CHARACTER, fakes, failure_then_run)
    assert fakes.costs.tagged == [(run, "failed")]


def test_costs_are_failed_if_the_review_hook_fails() -> None:
    """The ledger still tags them as published if the post was (see its tests)."""
    fakes = setup(OTHER_CHARACTER)

    async def publish(request_id: object) -> None:
        raise ValueError("database error")

    fakes.platform.publish_post = publish  # type: ignore[method-assign]

    async def scenario(handle: Handle, fakes: FakeDeps) -> WorkflowRef:
        await wait_for_review(handle, fakes)
        await handle.signal(PostWorkflow.review, ReviewDecision(decision="approved"))
        return await failure_then_run(handle, fakes)

    run = run_workflow(OTHER_CHARACTER, fakes, scenario)
    assert fakes.costs.tagged == [(run, "failed")]


def test_costs_of_a_cancelled_run_are_failed_and_it_stays_cancelled() -> None:
    fakes = setup(OTHER_CHARACTER)

    async def scenario(
        handle: Handle, fakes: FakeDeps
    ) -> tuple[WorkflowRef, WorkflowExecutionStatus | None]:
        await wait_for_review(handle, fakes)
        await handle.cancel()
        run = await failure_then_run(handle, fakes)
        return run, (await handle.describe()).status

    run, status = run_workflow(OTHER_CHARACTER, fakes, scenario)
    assert fakes.costs.tagged == [(run, "failed")]
    assert status == WorkflowExecutionStatus.CANCELED


def test_a_failure_to_tag_costs_never_changes_how_the_run_ends() -> None:
    fakes = setup(OTHER_CHARACTER)
    fakes.costs.error = ConnectionError("database unavailable")
    _, final = run_workflow(
        OTHER_CHARACTER, fakes, review_then_result(ReviewDecision(decision="approved"))
    )
    assert final.outcome == "approved"
    assert len(fakes.memory.posts) == 1
