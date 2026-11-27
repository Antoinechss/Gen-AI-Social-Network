"""PostWorkflow end to end on Temporal's time-skipping test server, with fake ports."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import uuid4

import pytest
from temporalio.client import WorkflowFailureError, WorkflowHandle
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.exceptions import ActivityError, ApplicationError
from temporalio.testing import WorkflowEnvironment

from genai_social.agents.schemas.loop import GenerationSpec, PostPlan
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.models import PostStatus, ReviewDecision
from genai_social.agents.workflows.post_workflow import PostWorkflow
from genai_social.agents.workflows.worker import build_worker
from tests.factories import HANDLE
from tests.fakes import FakeDeps
from tests.helpers import EMBODIED, FACELESS, critique, setup, spec

Handle = WorkflowHandle[PostWorkflow, PostStatus]
Scenario = Callable[[Handle], Awaitable[Any]]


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
                return await scenario(handle)

    return asyncio.run(main())


async def wait_for_outcome(handle: Handle, outcome: str) -> PostStatus:
    """Poll the status query (time is not skipped while polling)."""
    for _ in range(200):
        status = await handle.query(PostWorkflow.status)
        if status.outcome == outcome:
            return status
        await asyncio.sleep(0.05)
    raise AssertionError(f"workflow never reached {outcome!r}; last status: {status}")


def review_then_result(decision: ReviewDecision) -> Scenario:
    async def scenario(handle: Handle) -> tuple[PostStatus, PostStatus]:
        waiting = await wait_for_outcome(handle, "awaiting_review")
        await handle.signal(PostWorkflow.review, decision)
        return waiting, await handle.result()

    return scenario


async def result(handle: Handle) -> PostStatus:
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
    fakes = setup(FACELESS)
    _, final = run_workflow(
        FACELESS,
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
    fakes = setup(FACELESS)
    final = run_workflow(FACELESS, fakes, result)  # time skips past the 72h timer

    assert final.outcome == "rejected"
    assert final.reason == "expired"
    assert fakes.memory.feedback[-1].endswith("was rejected: expired")
    assert fakes.memory.posts == []


# --- Retry paths ---


def test_regenerate_reruns_generate_activity() -> None:
    fakes = setup(FACELESS, critique("regenerate"), critique("publish"))
    waiting, final = run_workflow(
        FACELESS, fakes, review_then_result(ReviewDecision(decision="approved"))
    )

    assert waiting.retries == 1
    assert final.outcome == "approved"
    assert len(fakes.media.specs) == 2
    assert fakes.llm.count(PostPlan) == 1
    assert fakes.platform.submitted[0].media_uri == "fake://media/2.mp4"


def test_replan_reruns_from_plan_activity() -> None:
    fakes = setup(FACELESS, critique("replan"), critique("publish"))
    waiting, _ = run_workflow(
        FACELESS, fakes, review_then_result(ReviewDecision(decision="approved"))
    )

    assert waiting.retries == 1
    assert fakes.llm.count(PostPlan) == 2
    assert fakes.llm.count(GenerationSpec) == 2


def test_drop_after_max_retries() -> None:
    fakes = setup(
        FACELESS, critique("regenerate"), critique("replan"), critique("regenerate")
    )
    final = run_workflow(FACELESS, fakes, result)

    assert final.outcome == "dropped"
    assert final.retries == 2
    assert final.reason is not None and "max retries (2) reached" in final.reason
    assert fakes.platform.submitted == []
    assert fakes.memory.posts == [] and fakes.memory.feedback == []


def test_step_failed_is_not_retried() -> None:
    images = (f"assets/personas/{HANDLE}/front.png",)
    fakes = setup(FACELESS, spec(reference_images=images))

    async def scenario(handle: Handle) -> PostStatus:
        with pytest.raises(WorkflowFailureError) as failure:
            await handle.result()
        activity_error = failure.value.cause
        assert isinstance(activity_error, ActivityError)
        app_error = activity_error.cause
        assert isinstance(app_error, ApplicationError)
        assert app_error.type == "StepFailed"
        assert app_error.non_retryable
        return await handle.query(PostWorkflow.status)

    status = run_workflow(FACELESS, fakes, scenario)

    assert status.outcome == "failed"
    assert status.step == "BuildSpec"
    assert fakes.llm.count(GenerationSpec) == 1  # one attempt, no activity retry
    assert fakes.media.specs == []
