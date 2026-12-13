"""The spawn workflows (docs/plans/spawn-wiring.md).

`SpawnDispatchWorkflow` is what the schedule `platform-spawn-dispatch` starts every 10 s: it
claims the phases the API queued and starts one `SpawnPhaseWorkflow` for each, then reaps.
A phase workflow runs one phase of one spawn and ends: nothing waits for a person. Both are
short, and the real guard against doing work twice is the claim in the database and the
paid calls' job keys, not Temporal's workflow ids.
"""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import WorkflowAlreadyStartedError

with workflow.unsafe.imports_passed_through():
    from genai_social.agents.workflows.spawn_activities import (
        NOT_BUILT,
        Reaped,
        SpawnActivities,
        SpawnClaim,
    )

DISPATCH_TIMEOUT = timedelta(seconds=60)
PHASE_TIMEOUT = timedelta(minutes=35)
"""The longest a phase may run: past it the reaper fails the spawn and refunds it."""
PHASE_RETRY = RetryPolicy(
    maximum_attempts=3,
    initial_interval=timedelta(seconds=30),
    backoff_coefficient=2.0,
    non_retryable_error_types=[NOT_BUILT, "NonTransientError", "NotImplementedError"],
)
"""A phase is safe to run again: what it saved is continued, never paid twice."""


@workflow.defn
class SpawnPhaseWorkflow:
    @workflow.run
    async def run(self, spawn_id: str, phase: str, seq: int) -> str:
        return await workflow.execute_activity_method(
            SpawnActivities.run_phase,
            args=[spawn_id, phase, seq],
            start_to_close_timeout=PHASE_TIMEOUT,
            retry_policy=PHASE_RETRY,
        )


@workflow.defn
class SpawnDispatchWorkflow:
    @workflow.run
    async def run(self) -> int:
        """Returns how many phases were started."""
        claims = await workflow.execute_activity_method(
            SpawnActivities.dispatch,
            start_to_close_timeout=DISPATCH_TIMEOUT,
            retry_policy=RetryPolicy(maximum_attempts=2),
        )
        started = 0
        for claim in claims:
            try:
                await workflow.start_child_workflow(
                    SpawnPhaseWorkflow.run,
                    args=[claim.spawn_id, claim.phase, claim.seq],
                    id=claim.workflow_id,
                    parent_close_policy=workflow.ParentClosePolicy.ABANDON,
                )
                started += 1
            except WorkflowAlreadyStartedError:
                pass  # it is running: the claim only moved its lease
        reaped: Reaped = await workflow.execute_activity_method(
            SpawnActivities.reap,
            start_to_close_timeout=DISPATCH_TIMEOUT,
            retry_policy=RetryPolicy(maximum_attempts=2),
        )
        if reaped.expired or reaped.failed:
            workflow.logger.info(
                "spawns reaped: %d expired, %d failed", reaped.expired, reaped.failed
            )
        return started


__all__ = ["SpawnClaim", "SpawnDispatchWorkflow", "SpawnPhaseWorkflow"]
