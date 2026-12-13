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
    from genai_social.agents.workflows.activities import PostingActivities
    from genai_social.agents.workflows.common import (
        DEFAULT_RETRY,
        DEFAULT_TIMEOUT,
    )
    from genai_social.agents.workflows.models import ReviewDecision, ReviewInput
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
        outcome: str = await workflow.execute_activity_method(
            SpawnActivities.run_phase,
            args=[spawn_id, phase, seq],
            start_to_close_timeout=PHASE_TIMEOUT,
            retry_policy=PHASE_RETRY,
        )
        if phase == "intro" and outcome == "done":
            # The video is made: it goes to its owner. One review per intro made.
            try:
                await workflow.start_child_workflow(
                    SpawnIntroReviewWorkflow.run,
                    spawn_id,
                    id=f"spawn-{spawn_id}-review-{seq}",
                    parent_close_policy=workflow.ParentClosePolicy.ABANDON,
                )
            except WorkflowAlreadyStartedError:
                pass
        return outcome


REVIEW_WAIT = timedelta(days=30)
"""How long the owner may take to look at an intro. Nothing happens when it passes: the
post stays in the queue, and the spawn is not charged anything more."""


@workflow.defn
class SpawnIntroReviewWorkflow:
    """The intro video as a post waiting for its owner. It is signalled by the admin's
    review queue like any post (`review`); approving makes the genial public, rejecting
    it once makes the video again, and twice archives the genial and refunds the ticket."""

    def __init__(self) -> None:
        self._decision: ReviewDecision | None = None

    @workflow.run
    async def run(self, spawn_id: str) -> str:
        review: ReviewInput = await workflow.execute_activity_method(
            SpawnActivities.submit_intro,
            spawn_id,
            start_to_close_timeout=DISPATCH_TIMEOUT,
            retry_policy=PHASE_RETRY,
        )
        try:
            await workflow.wait_condition(
                lambda: self._decision is not None, timeout=REVIEW_WAIT
            )
        except TimeoutError:
            return "waiting"
        decision = self._decision
        assert decision is not None
        if decision.decision == "approved":
            await workflow.execute_activity_method(
                PostingActivities.on_post_approved,
                review,
                start_to_close_timeout=DEFAULT_TIMEOUT,
                retry_policy=DEFAULT_RETRY,
            )
            await workflow.execute_activity_method(
                SpawnActivities.intro_approved,
                spawn_id,
                start_to_close_timeout=DEFAULT_TIMEOUT,
                retry_policy=DEFAULT_RETRY,
            )
            return "approved"
        await workflow.execute_activity_method(
            PostingActivities.on_post_rejected,
            review.model_copy(update={"reason": decision.reason}),
            start_to_close_timeout=DEFAULT_TIMEOUT,
            retry_policy=DEFAULT_RETRY,
        )
        outcome: str = await workflow.execute_activity_method(
            SpawnActivities.intro_rejected,
            spawn_id,
            start_to_close_timeout=DEFAULT_TIMEOUT,
            retry_policy=DEFAULT_RETRY,
        )
        return outcome

    @workflow.signal
    def review(self, decision: ReviewDecision) -> None:
        """The admin's decision, sent as to a PostWorkflow (the signal's name)."""
        if self._decision is None:
            self._decision = decision

    @workflow.query
    def status(self) -> str:
        return "decided" if self._decision else "awaiting_review"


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
