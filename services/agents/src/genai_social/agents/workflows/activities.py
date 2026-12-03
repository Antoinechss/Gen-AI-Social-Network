"""Temporal activities: one per I/O step of the posting pipeline, plus review hooks.

Dependencies come from the PostingActivities instance the worker is built with
(a worker-level container), never from module globals.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from temporalio import activity
from temporalio.exceptions import ApplicationError

from genai_social.agents.reasoning import hooks
from genai_social.agents.reasoning.archetype_steps import (
    ContinuityCheck,
    FactCheckGate,
    KnowledgeResearch,
    TopicDedup,
)
from genai_social.agents.reasoning.canon import (
    CanonCheck,
    SideCharacterCheck,
    extract_canon,
)
from genai_social.agents.reasoning.context import (
    Drop,
    PipelineContext,
    Rewind,
    Step,
    StepFailed,
    StepName,
)
from genai_social.agents.reasoning.drafting_steps import (
    DraftText,
    FactCheck,
    MediaCritique,
    TextCritique,
    WriteSpec,
)
from genai_social.agents.reasoning.llm_output import OutputValidationError
from genai_social.agents.reasoning.ports import (
    BudgetExceeded,
    PipelineDeps,
    StoryStore,
    TransientError,
    WorkflowRef,
)
from genai_social.agents.reasoning.research import GroundedResearch
from genai_social.agents.reasoning.steps import (
    BuildSpec,
    Critique,
    Generate,
    Observe,
    Plan,
    Reflect,
    SubmitForReview,
)
from genai_social.agents.schemas.memory import DecisionRecord
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.common import (
    NON_TRANSIENT,
    budget_exceeded_error,
    output_invalid_error,
    step_failed_error,
)
from genai_social.agents.workflows.models import CanonInput, ReviewInput, StepOutcome

logger = logging.getLogger(__name__)

HEARTBEAT_INTERVAL_S = 10.0
TRANSIENT_ERRORS = (TransientError, TimeoutError, ConnectionError)


def activity_time() -> datetime:
    """When the activity was scheduled: the workflow's clock, not the machine's."""
    try:
        return activity.info().scheduled_time
    except RuntimeError:  # not in an activity
        return datetime.now(UTC)


async def _trace(
    story: StoryStore | None,
    step: Step,
    ctx: PipelineContext,
    result: str,
    reason: str | None,
    rewind_to: str | None = None,
) -> None:
    """One decision record per step, failed checks included. It never breaks a run."""
    if story is None or getattr(step, "traces_itself", False):
        return
    try:
        run_id = activity.info().workflow_run_id
    except RuntimeError:
        run_id = None
    record = DecisionRecord(
        persona_id=ctx.persona.core.id,
        step=step.name,
        at=activity_time(),
        run_id=run_id,
        inputs={"retries": ctx.retries, "feedback": len(ctx.feedback)},
        output={"result": result, "rewind_to": rewind_to},
        reasoning=reason,
    )
    try:
        await story.record_decision(record)
    except Exception:
        logger.warning("couldn't record the %s decision", step.name, exc_info=True)


async def _run_step(
    step: Step, ctx: PipelineContext, story: StoryStore | None = None
) -> StepOutcome:
    try:
        outcome = StepOutcome(kind="continue", ctx=await step.run(ctx))
    except Rewind as rewind:
        outcome = StepOutcome.from_rewind(rewind)
    except Drop as drop:
        outcome = StepOutcome.from_drop(drop)
    except StepFailed as exc:
        await _trace(story, step, ctx, "failed", str(exc))
        raise step_failed_error(exc) from exc
    except OutputValidationError as exc:  # the model already had its retries
        await _trace(story, step, ctx, "failed", "the model's answer was invalid")
        raise output_invalid_error(exc) from exc
    except BudgetExceeded as exc:
        await _trace(story, step, ctx, "skipped", str(exc))
        raise budget_exceeded_error(exc) from exc
    await _trace(story, step, ctx, outcome.kind, outcome.reason, outcome.rewind_to)
    return outcome


class PostingActivities:
    def __init__(
        self, deps: PipelineDeps, heartbeat_interval_s: float = HEARTBEAT_INTERVAL_S
    ) -> None:
        self._deps = deps
        self._heartbeat_interval_s = heartbeat_interval_s

    def all(self) -> list[Callable[..., Awaitable[Any]]]:
        """Every activity, for Worker(activities=...)."""
        return [
            self.load_persona,
            self.observe,
            self.reflect,
            self.plan,
            self.continuity_check,
            self.topic_dedup,
            self.knowledge_research,
            self.build_spec,
            self.generate,
            self.critique,
            self.fact_check_gate,
            self.submit_for_review,
            self.grounded_research,
            self.draft_text,
            self.fact_check,
            self.write_spec,
            self.text_critique,
            self.media_critique,
            self.canon_check,
            self.side_character_check,
            self.extract_canon,
            self.on_post_approved,
            self.on_post_rejected,
        ]

    @activity.defn(name="load_persona")
    async def load_persona(self, persona_id: UUID) -> Persona:
        return await self._deps.personas.get(persona_id)

    # --- Pipeline steps ---

    @activity.defn(name="observe")
    async def observe(self, ctx: PipelineContext) -> StepOutcome:
        return await _run_step(Observe(self._deps), ctx, self._deps.story)

    @activity.defn(name="reflect")
    async def reflect(self, ctx: PipelineContext) -> StepOutcome:
        return await _run_step(Reflect(self._deps), ctx, self._deps.story)

    @activity.defn(name="plan")
    async def plan(self, ctx: PipelineContext) -> StepOutcome:
        return await _run_step(Plan(self._deps), ctx, self._deps.story)

    @activity.defn(name="continuity_check")
    async def continuity_check(self, ctx: PipelineContext) -> StepOutcome:
        return await _run_step(ContinuityCheck(self._deps), ctx, self._deps.story)

    @activity.defn(name="topic_dedup")
    async def topic_dedup(self, ctx: PipelineContext) -> StepOutcome:
        return await _run_step(TopicDedup(self._deps), ctx, self._deps.story)

    @activity.defn(name="knowledge_research")
    async def knowledge_research(self, ctx: PipelineContext) -> StepOutcome:
        return await _run_step(KnowledgeResearch(self._deps), ctx, self._deps.story)

    @activity.defn(name="build_spec")
    async def build_spec(self, ctx: PipelineContext) -> StepOutcome:
        return await _run_step(BuildSpec(self._deps), ctx, self._deps.story)

    @activity.defn(name="generate")
    async def generate(self, ctx: PipelineContext) -> StepOutcome:
        """Heartbeats while the media provider works. Only transient errors are
        left retryable; anything else unexpected is marked non-retryable."""
        try:
            return await self._with_heartbeats(
                Generate(self._deps), ctx, "waiting for media provider"
            )
        except (*TRANSIENT_ERRORS, ApplicationError):
            raise
        except Exception as exc:
            raise ApplicationError(
                f"{type(exc).__name__}: {exc}", type=NON_TRANSIENT, non_retryable=True
            ) from exc

    async def _with_heartbeats(
        self, step: Step, ctx: PipelineContext, detail: str
    ) -> StepOutcome:
        task = asyncio.create_task(_run_step(step, ctx, self._deps.story))
        try:
            while True:
                done, _ = await asyncio.wait({task}, timeout=self._heartbeat_interval_s)
                if done:
                    return task.result()
                activity.heartbeat(detail)
        finally:
            task.cancel()  # no-op once finished; stops the step on cancellation

    @activity.defn(name="critique")
    async def critique(self, ctx: PipelineContext) -> StepOutcome:
        return await _run_step(Critique(self._deps), ctx, self._deps.story)

    @activity.defn(name="fact_check_gate")
    async def fact_check_gate(self, ctx: PipelineContext) -> StepOutcome:
        return await _run_step(FactCheckGate(self._deps), ctx, self._deps.story)

    @activity.defn(name="submit_for_review")
    async def submit_for_review(self, ctx: PipelineContext) -> StepOutcome:
        """Stores the calling PostWorkflow run with the post, so the admin review
        tool knows where to send the decision."""
        info = activity.info()
        workflow = (
            WorkflowRef(info.workflow_id, info.workflow_run_id)
            if info.workflow_id and info.workflow_run_id
            else None
        )
        return await _run_step(
            SubmitForReview(self._deps, workflow=workflow), ctx, self._deps.story
        )

    @activity.defn(name="grounded_research")
    async def grounded_research(self, ctx: PipelineContext) -> StepOutcome:
        """Heartbeats: several model calls and page downloads."""
        return await self._with_heartbeats(
            GroundedResearch(self._deps), ctx, "researching"
        )

    @activity.defn(name="draft_text")
    async def draft_text(self, ctx: PipelineContext) -> StepOutcome:
        return await _run_step(DraftText(self._deps), ctx, self._deps.story)

    @activity.defn(name="fact_check")
    async def fact_check(self, ctx: PipelineContext) -> StepOutcome:
        return await _run_step(FactCheck(self._deps), ctx, self._deps.story)

    @activity.defn(name="write_spec")
    async def write_spec(self, ctx: PipelineContext) -> StepOutcome:
        return await _run_step(WriteSpec(self._deps), ctx, self._deps.story)

    @activity.defn(name="text_critique")
    async def text_critique(self, ctx: PipelineContext) -> StepOutcome:
        return await _run_step(TextCritique(self._deps), ctx, self._deps.story)

    @activity.defn(name="media_critique")
    async def media_critique(self, ctx: PipelineContext) -> StepOutcome:
        return await _run_step(MediaCritique(self._deps), ctx, self._deps.story)

    # --- Review hooks ---

    @activity.defn(name="extract_canon")
    async def extract_canon(self, request: CanonInput) -> int:
        """The published post's facts join canon (issue #56). Never fails the run: the
        post is published whatever happens here."""
        try:
            return await extract_canon(
                self._deps, request.persona, request.request, request.narration
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "canon not taken from the post of @%s: %s",
                request.persona.core.handle,
                type(exc).__name__,
            )
            return 0

    @activity.defn(name="canon_check")
    async def canon_check(self, ctx: PipelineContext) -> StepOutcome:
        return await _run_step(CanonCheck(self._deps), ctx, self._deps.story)

    @activity.defn(name="side_character_check")
    async def side_character_check(self, ctx: PipelineContext) -> StepOutcome:
        return await _run_step(SideCharacterCheck(self._deps), ctx, self._deps.story)

    @activity.defn(name="on_post_approved")
    async def on_post_approved(self, review: ReviewInput) -> None:
        await hooks.on_post_approved(
            review.request, review.persona, self._deps, at=activity_time()
        )

    @activity.defn(name="on_post_rejected")
    async def on_post_rejected(self, review: ReviewInput) -> None:
        reason = review.reason or "no reason given"
        await hooks.on_post_rejected(
            review.request, review.persona, self._deps, reason, at=activity_time()
        )


StepActivity = Callable[[PostingActivities, PipelineContext], Awaitable[StepOutcome]]

STEP_ACTIVITIES: dict[StepName, StepActivity] = {
    "Observe": PostingActivities.observe,
    "Reflect": PostingActivities.reflect,
    "Plan": PostingActivities.plan,
    "ContinuityCheck": PostingActivities.continuity_check,
    "TopicDedup": PostingActivities.topic_dedup,
    "CanonCheck": PostingActivities.canon_check,
    "SideCharacterCheck": PostingActivities.side_character_check,
    "KnowledgeResearch": PostingActivities.knowledge_research,
    "BuildSpec": PostingActivities.build_spec,
    "Generate": PostingActivities.generate,
    "Critique": PostingActivities.critique,
    "FactCheckGate": PostingActivities.fact_check_gate,
    "SubmitForReview": PostingActivities.submit_for_review,
    "GroundedResearch": PostingActivities.grounded_research,
    "DraftText": PostingActivities.draft_text,
    "FactCheck": PostingActivities.fact_check,
    "WriteSpec": PostingActivities.write_spec,
    "TextCritique": PostingActivities.text_critique,
    "MediaCritique": PostingActivities.media_critique,
}
"""Activity for each I/O step; local steps (see pipeline.LOCAL_STEPS) run in the workflow."""
