"""MetricsWorkflow: one capture, with the same timestamp on every attempt."""

from uuid import uuid4

from temporalio.client import Client

from genai_social.agents.workflows.metrics_workflow import MetricsWorkflow
from genai_social.agents.workflows.models import MetricsResult
from tests.fakes import FakeDeps
from tests.helpers import FACELESS, in_temporal, setup


def capture(fakes: FakeDeps) -> MetricsResult:
    async def scenario(client: Client, task_queue: str) -> MetricsResult:
        return await client.execute_workflow(
            MetricsWorkflow.run, id=f"metrics-{uuid4()}", task_queue=task_queue
        )

    result = in_temporal(fakes, scenario)
    assert isinstance(result, MetricsResult)
    return result


def test_captures_once() -> None:
    fakes = setup(FACELESS)
    result = capture(fakes)
    assert fakes.platform.captures == [result.captured_at]
    assert result.snapshots == len(fakes.platform.observation.recent_posts)


def test_retries_use_the_same_timestamp_so_nothing_is_written_twice() -> None:
    fakes = setup(FACELESS)
    fakes.platform.capture_failures = 2
    result = capture(fakes)
    assert fakes.platform.captures == [result.captured_at] * 3


def test_no_model_is_called() -> None:
    fakes = setup(FACELESS)
    capture(fakes)
    assert fakes.llm.calls == []
