"""Activity-level behaviour: heartbeats, error classification, outcomes as data."""

import asyncio
from typing import Any

import pytest
from temporalio.exceptions import ApplicationError
from temporalio.testing import ActivityEnvironment

from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.ports import TransientError
from genai_social.agents.workflows.activities import PostingActivities
from genai_social.agents.workflows.models import StepOutcome
from tests.factories import HANDLE
from tests.fakes import FakeMedia
from tests.helpers import OTHER_CHARACTER, critique, plan, setup, spec
from tests.timing import scaled

READY_TO_GENERATE = PipelineContext(persona=OTHER_CHARACTER, plan=plan(), spec=spec())


def run_activity(fn: Any, *args: Any, env: ActivityEnvironment | None = None) -> Any:
    return asyncio.run((env or ActivityEnvironment()).run(fn, *args))


def test_generate_heartbeats_while_waiting_on_media() -> None:
    # The media provider only "finishes" once three heartbeats were sent, so the
    # test depends on heartbeats happening, not on how fast the machine is.
    provider_done = asyncio.Event()
    fakes = setup(OTHER_CHARACTER, media=FakeMedia(gate=provider_done))
    activities = PostingActivities(fakes.deps, heartbeat_interval_s=0.01)
    env = ActivityEnvironment()
    beats: list[Any] = []

    def on_heartbeat(*details: Any) -> None:
        beats.append(details)
        if len(beats) == 3:
            provider_done.set()

    env.on_heartbeat = on_heartbeat

    async def main() -> Any:
        return await asyncio.wait_for(
            env.run(activities.generate, READY_TO_GENERATE), scaled()
        )

    outcome = asyncio.run(main())

    assert outcome.kind == "continue"
    assert outcome.ctx.media_uri == "fake://media/1.mp4"
    assert len(beats) >= 3
    assert beats[0] == ("waiting for media provider",)


@pytest.mark.parametrize(
    "error", [TransientError("429 rate limited"), TimeoutError(), ConnectionError()]
)
def test_generate_leaves_transient_errors_retryable(error: Exception) -> None:
    fakes = setup(OTHER_CHARACTER, media=FakeMedia(errors=[error]))
    activities = PostingActivities(fakes.deps)

    with pytest.raises(type(error)):
        run_activity(activities.generate, READY_TO_GENERATE)


def test_generate_marks_other_errors_non_retryable() -> None:
    fakes = setup(
        OTHER_CHARACTER, media=FakeMedia(errors=[ValueError("content policy")])
    )
    activities = PostingActivities(fakes.deps)

    with pytest.raises(ApplicationError) as raised:
        run_activity(activities.generate, READY_TO_GENERATE)
    assert raised.value.non_retryable
    assert raised.value.type == "NonTransientError"


def test_step_failed_becomes_non_retryable_application_error() -> None:
    images = (f"assets/personas/{HANDLE}/not_registered.png",)
    fakes = setup(OTHER_CHARACTER, spec(reference_images=images))
    activities = PostingActivities(fakes.deps)
    ctx = PipelineContext(persona=OTHER_CHARACTER, plan=plan())

    with pytest.raises(ApplicationError) as raised:
        run_activity(activities.build_spec, ctx)
    assert raised.value.non_retryable
    assert raised.value.type == "StepFailed"


def test_rewind_is_returned_as_data() -> None:
    fakes = setup(OTHER_CHARACTER, critique("replan"))
    activities = PostingActivities(fakes.deps)
    ctx = READY_TO_GENERATE.model_copy(update={"media_uri": "fake://media/1.mp4"})

    outcome: StepOutcome = run_activity(activities.critique, ctx)

    assert outcome.kind == "rewind"
    assert outcome.rewind_to == "Plan"
    assert outcome.reason == "critique asked to replan: needs replan"
