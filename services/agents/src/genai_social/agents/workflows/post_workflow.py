"""PostWorkflow: one post for one persona, from observation to admin review.

The step order and the rewind/retry/drop logic are not reimplemented here: the
workflow feeds activity-backed steps to the same `run_pipeline` used locally.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, FailureError

with workflow.unsafe.imports_passed_through():
    from genai_social.agents.reasoning.context import (
        PipelineContext,
        Step,
        StepFailed,
        StepName,
        need,
    )
    from genai_social.agents.reasoning.pipeline import (
        LOCAL_STEPS,
        MAX_RETRIES,
        run_pipeline,
        step_names,
    )
    from genai_social.agents.reasoning.ports import CostOutcome
    from genai_social.agents.workflows.activities import (
        STEP_ACTIVITIES,
        PostingActivities,
    )
    from genai_social.agents.workflows.common import (
        DEFAULT_RETRY,
        DEFAULT_TIMEOUT,
        NON_RETRYABLE,
        skipped_for_budget,
        step_failed_error,
    )
    from genai_social.agents.workflows.cost_activities import CostActivities
    from genai_social.agents.workflows.models import (
        CanonInput,
        PostStatus,
        ReviewDecision,
        ReviewInput,
        TagOutcomeInput,
    )

REVIEW_TIMEOUT = timedelta(hours=72)
GENERATE_TIMEOUT = timedelta(minutes=15)
GENERATE_HEARTBEAT_TIMEOUT = timedelta(minutes=1)
RESEARCH_TIMEOUT = timedelta(minutes=12)
"""Up to four model calls (each has its own deadline) and several page downloads."""

GENERATE_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=10),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(minutes=2),
    maximum_attempts=5,
    non_retryable_error_types=NON_RETRYABLE,
)


PATIENT_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=10),
    backoff_coefficient=4.0,
    maximum_interval=timedelta(minutes=10),
    maximum_attempts=6,
    non_retryable_error_types=NON_RETRYABLE,
)
"""For a step that calls a model: a provider's error or a timeout is tried again over
about 20 minutes (10s, 40s, 160s, then 10 minutes twice), not lost in 3 seconds."""

PATIENT_PATCH = "patient-retries"
"""workflow.patched() id: before it, those steps had the default 3 quick attempts."""

CHECKS_BEFORE_MEDIA = "checks-before-media"
"""workflow.patched() id: before it, the critique and fact check came after Generate."""

CANON_PATCH = "canon-checks"
"""workflow.patched() id: before it, no repetition, canon or side character checks, and
no canon taken from a published post."""
CANON_TIMEOUT = timedelta(minutes=5)
"""Two model calls and embeddings."""

COST_OUTCOME_PATCH = "tag-cost-outcome"
"""workflow.patched() id: before it, runs ended without tagging their costs."""
COST_OUTCOMES: dict[str, CostOutcome] = {
    "approved": "published",
    "rejected": "rejected",
    "dropped": "dropped",
}
"""PostStatus.outcome of a run that returned -> the outcome of its costs."""
TAG_RETRY = RetryPolicy(maximum_attempts=10, non_retryable_error_types=NON_RETRYABLE)


def _step_retry(is_generate: bool) -> RetryPolicy:
    if is_generate:
        return GENERATE_RETRY
    return PATIENT_RETRY if workflow.patched(PATIENT_PATCH) else DEFAULT_RETRY


@dataclass(frozen=True)
class _WorkflowStep:
    """One pipeline step inside the workflow: local steps run inline, I/O steps as activities."""

    name: StepName
    on_enter: Callable[[StepName, int], None]

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        self.on_enter(self.name, ctx.retries)
        if self.name in LOCAL_STEPS:
            return await LOCAL_STEPS[self.name]().run(ctx)
        is_generate = self.name == "Generate"
        timeout = {
            "Generate": GENERATE_TIMEOUT,
            "GroundedResearch": RESEARCH_TIMEOUT,
        }.get(self.name)
        outcome = await workflow.execute_activity_method(
            STEP_ACTIVITIES[self.name],
            ctx,
            start_to_close_timeout=timeout or DEFAULT_TIMEOUT,
            heartbeat_timeout=GENERATE_HEARTBEAT_TIMEOUT if timeout else None,
            retry_policy=_step_retry(is_generate),
        )
        return outcome.unwrap()


@workflow.defn
class PostWorkflow:
    def __init__(self) -> None:
        self._status = PostStatus()
        self._review: ReviewDecision | None = None

    @workflow.run
    async def run(self, persona_id: UUID) -> PostStatus:
        try:
            status = await self._run(persona_id)
        except (FailureError, asyncio.CancelledError):  # failed or cancelled
            await self._tag_costs("failed")
            raise
        await self._tag_costs(COST_OUTCOMES[status.outcome])
        return status

    async def _tag_costs(self, outcome: CostOutcome) -> None:
        """Last step of every run. It never changes how the run ends."""
        if not workflow.patched(COST_OUTCOME_PATCH):
            return
        try:
            await workflow.execute_activity_method(
                CostActivities.tag_outcome,
                TagOutcomeInput(outcome=outcome),
                start_to_close_timeout=DEFAULT_TIMEOUT,
                retry_policy=TAG_RETRY,
            )
        except ActivityError as exc:
            workflow.logger.warning(
                "costs not tagged as %s: %s", outcome, exc.cause or exc
            )

    async def _run(self, persona_id: UUID) -> PostStatus:
        persona = await workflow.execute_activity_method(
            PostingActivities.load_persona,
            persona_id,
            start_to_close_timeout=DEFAULT_TIMEOUT,
            retry_policy=DEFAULT_RETRY,
        )
        checks_before_media = workflow.patched(CHECKS_BEFORE_MEDIA)
        canon = workflow.patched(CANON_PATCH)
        steps: list[Step] = [
            _WorkflowStep(name, self._enter_step)
            for name in step_names(
                persona,
                checks_before_media=checks_before_media,
                canon_checks=canon,
            )
        ]
        try:
            result = await run_pipeline(
                steps,
                PipelineContext(persona=persona),
                max_retries=MAX_RETRIES,
                log=workflow.logger,
            )
        except StepFailed as exc:  # raised by a local step or by the pipeline itself
            self._finish("failed", str(exc))
            raise step_failed_error(exc) from exc
        except ActivityError as exc:
            if (reason := skipped_for_budget(exc)) is not None:
                # Later steps need this one's result, and skipping a gate would let an
                # unchecked post through: skipping a step drops the post.
                skipped = f"{self._status.step} skipped: {reason}"
                workflow.logger.warning(
                    "@%s post dropped: %s", persona.core.handle, skipped
                )
                return self._finish("dropped", skipped)
            self._finish("failed", str(exc.cause or exc))
            raise

        if result.status == "dropped":
            return self._finish("dropped", result.reason, result.context.retries)

        request = need(result.context.publish_request, "publish_request")
        self._update(step="AwaitingReview", outcome="awaiting_review")
        decision = await self._wait_for_review()

        hook = (
            PostingActivities.on_post_approved
            if decision.decision == "approved"
            else PostingActivities.on_post_rejected
        )
        self._update(step=f"on_post_{decision.decision}")
        await workflow.execute_activity_method(
            hook,
            ReviewInput(persona=persona, request=request, reason=decision.reason),
            start_to_close_timeout=DEFAULT_TIMEOUT,
            retry_policy=DEFAULT_RETRY,
        )
        if canon and decision.decision == "approved":
            draft = result.context.draft
            await self._extract_canon(
                CanonInput(
                    persona=persona,
                    request=request,
                    narration=draft.narration if draft else None,
                )
            )
        return self._finish(decision.decision, decision.reason)

    async def _extract_canon(self, request: CanonInput) -> None:
        """It never changes how the run ends: the post is published."""
        self._update(step="ExtractCanon")
        try:
            await workflow.execute_activity_method(
                PostingActivities.extract_canon,
                request,
                start_to_close_timeout=CANON_TIMEOUT,
                retry_policy=DEFAULT_RETRY,
            )
        except ActivityError as exc:
            workflow.logger.warning("canon not extracted: %s", exc.cause or exc)

    @workflow.signal
    def review(self, decision: ReviewDecision) -> None:
        """Admin decision. Ignored unless the post has been submitted and not yet reviewed."""
        submitted = (
            self._status.outcome == "awaiting_review"
            or self._status.step == "SubmitForReview"
        )
        if self._review is not None or not submitted:
            workflow.logger.warning(
                "ignoring review signal (outcome=%s, step=%s)",
                self._status.outcome,
                self._status.step,
            )
            return
        self._review = decision

    @workflow.query
    def status(self) -> PostStatus:
        return self._status

    async def _wait_for_review(self) -> ReviewDecision:
        try:
            await workflow.wait_condition(
                lambda: self._review is not None, timeout=REVIEW_TIMEOUT
            )
        except TimeoutError:
            return ReviewDecision(decision="rejected", reason="expired")
        return need(self._review, "review")

    def _enter_step(self, name: StepName, retries: int) -> None:
        self._update(step=name, retries=retries)

    def _update(self, **changes: object) -> None:
        self._status = self._status.model_copy(update=changes)

    def _finish(
        self, outcome: str, reason: str | None, retries: int | None = None
    ) -> PostStatus:
        changes: dict[str, object] = {"outcome": outcome, "reason": reason}
        if retries is not None:
            changes["retries"] = retries
        self._update(**changes)
        return self._status
