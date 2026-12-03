"""ImportedPostWorkflow: a video made outside the pipeline goes to the admin review.

The words are drafted and checked by the usual steps, the video gets its media critique,
and the decision runs the same hooks as any post. No step here generates media.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from temporalio import workflow
from temporalio.exceptions import ActivityError, ApplicationError, FailureError

with workflow.unsafe.imports_passed_through():
    from genai_social.agents.reasoning.context import (
        PipelineContext,
        Step,
        StepFailed,
        StepName,
        need,
    )
    from genai_social.agents.reasoning.pipeline import MAX_RETRIES, run_pipeline
    from genai_social.agents.reasoning.ports import CostOutcome
    from genai_social.agents.workflows.activities import (
        STEP_ACTIVITIES,
        PostingActivities,
    )
    from genai_social.agents.workflows.common import (
        DEFAULT_RETRY,
        DEFAULT_TIMEOUT,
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
    from genai_social.agents.workflows.post_workflow import (
        CANON_TIMEOUT,
        COST_OUTCOMES,
        REVIEW_TIMEOUT,
        TAG_RETRY,
    )

IMPORT_STEPS: tuple[StepName, ...] = (
    "DraftText",
    "CanonCheck",
    "SideCharacterCheck",
    "TextCritique",
    "MediaCritique",
    "SubmitForReview",
)
STEP_TIMEOUT = timedelta(minutes=5)
"""The media critique downloads the video and takes frames from it first."""


@dataclass(frozen=True)
class _ImportStep:
    name: StepName
    on_enter: Callable[[StepName, int], None]

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        self.on_enter(self.name, ctx.retries)
        outcome = await workflow.execute_activity_method(
            STEP_ACTIVITIES[self.name],
            ctx,
            start_to_close_timeout=STEP_TIMEOUT,
            retry_policy=DEFAULT_RETRY,
        )
        if (
            self.name == "TextCritique"
            and outcome.kind == "rewind"
            and outcome.rewind_to != "DraftText"
        ):
            # The video and its idea can't change: the findings stay with the post,
            # for the admin to judge.
            return outcome.ctx
        ctx = outcome.unwrap()
        if self.name == "DraftText":
            # Only the caption is new: the words spoken in the video are what they are.
            spec = need(ctx.spec, "spec")
            draft = need(ctx.draft, "draft").model_copy(
                update={
                    "narration": spec.narration_script,
                    "duration_s": spec.duration_s,
                }
            )
            ctx = ctx.model_copy(update={"draft": draft})
        if self.name == "MediaCritique" and ctx.media_critique is None:
            raise StepFailed(
                "the video couldn't be viewed: nothing is submitted without its "
                "media critique"
            )
        return ctx


@workflow.defn
class ImportedPostWorkflow:
    def __init__(self) -> None:
        self._status = PostStatus()
        self._review: ReviewDecision | None = None

    @workflow.run
    async def run(self, ctx: PipelineContext) -> PostStatus:
        try:
            status = await self._run(ctx)
        except (FailureError, asyncio.CancelledError):  # failed or cancelled
            await self._tag_costs("failed")
            raise
        await self._tag_costs(COST_OUTCOMES[status.outcome])
        return status

    async def _run(self, ctx: PipelineContext) -> PostStatus:
        steps: list[Step] = [_ImportStep(name, self._enter) for name in IMPORT_STEPS]
        try:
            result = await run_pipeline(
                steps, ctx, max_retries=MAX_RETRIES, log=workflow.logger
            )
        except StepFailed as exc:  # also a rewind to a step an import doesn't have
            raise step_failed_error(exc) from exc
        if result.status == "dropped":
            # A failure, so that the import can be run again.
            raise ApplicationError(
                f"not submitted: {result.reason}", type="Dropped", non_retryable=True
            )
        persona = result.context.persona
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
        if decision.decision == "approved":
            await self._extract_canon(
                CanonInput(
                    persona=persona,
                    request=request,
                    narration=need(result.context.spec, "spec").narration_script,
                )
            )
        self._update(outcome=decision.decision, reason=decision.reason)
        return self._status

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

    async def _tag_costs(self, outcome: CostOutcome) -> None:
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

    @workflow.signal
    def review(self, decision: ReviewDecision) -> None:
        """The admin's decision, sent like to a PostWorkflow (the signal's name)."""
        submitted = (
            self._status.outcome == "awaiting_review"
            or self._status.step == "SubmitForReview"
        )
        if self._review is not None or not submitted:
            workflow.logger.warning(
                "ignoring review signal (step=%s)", self._status.step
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

    def _enter(self, name: StepName, retries: int) -> None:
        self._update(step=name, retries=retries)

    def _update(self, **changes: object) -> None:
        self._status = self._status.model_copy(update=changes)
