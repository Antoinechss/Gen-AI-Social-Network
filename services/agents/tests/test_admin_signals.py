"""The admin tool's signal reaches the right PostWorkflow run, with the run
recorded at submission (Temporal time-skipping server, fake ports)."""

import pytest
from temporalio.client import Client

from genai_social.admin.signals import SignalFailed, TemporalReviewSignaller
from genai_social.agents.reasoning.ports import WorkflowRef
from genai_social.agents.workflows.models import PostStatus, ReviewDecision
from genai_social.agents.workflows.post_workflow import PostWorkflow
from tests.helpers import EMBODIED, in_temporal, setup
from tests.timing import wait_for_event, wait_until


def test_signaller_delivers_the_decision_to_the_recorded_run() -> None:
    fakes = setup(EMBODIED)
    decision = ReviewDecision(decision="rejected", reason="off-brand colours")

    async def scenario(client: Client, task_queue: str) -> tuple[PostStatus, str]:
        handle = await client.start_workflow(
            PostWorkflow.run, EMBODIED.core.id, id="post-admin", task_queue=task_queue
        )
        await wait_for_event(fakes.platform.submitted_event, "submission for review")

        async def awaiting() -> bool:
            status = await handle.query(PostWorkflow.status)
            return status.outcome == "awaiting_review"

        await wait_until(awaiting, "awaiting_review")

        # The submit activity recorded exactly this run with the post.
        [context] = fakes.platform.contexts
        assert context is not None and context.critique is not None
        assert context.workflow == WorkflowRef(
            "post-admin", handle.first_execution_run_id or ""
        )

        async def connect() -> Client:
            return client

        signaller = TemporalReviewSignaller(connect)
        await signaller.send(context.workflow, decision)
        final = await handle.result()

        with pytest.raises(SignalFailed, match="post-admin") as finished:
            await signaller.send(context.workflow, decision)  # run already completed
        return final, str(finished.value)

    final, _ = in_temporal(fakes, scenario)
    assert (final.outcome, final.reason) == ("rejected", "off-brand colours")
    assert fakes.platform.rejected_posts[0][1] == "off-brand colours"
