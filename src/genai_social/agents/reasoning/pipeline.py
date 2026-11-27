"""Assemble and run the posting pipeline for one persona (plain async, no Temporal yet)."""

import logging

from genai_social.agents.reasoning.archetype_steps import (
    ContinuityCheck,
    FactCheckGate,
    IdentityInjection,
    KnowledgeResearch,
    SignatureInjection,
    TopicDedup,
)
from genai_social.agents.reasoning.context import (
    Drop,
    PipelineContext,
    PipelineResult,
    Rewind,
    Step,
    StepFailed,
)
from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.reasoning.steps import (
    BuildSpec,
    Critique,
    Generate,
    Observe,
    Plan,
    Reflect,
    SubmitForReview,
)
from genai_social.agents.schemas.archetypes import (
    EmbodiedModule,
    FacelessModule,
    PartialModule,
)
from genai_social.agents.schemas.persona import Persona

logger = logging.getLogger(__name__)

MAX_RETRIES = 2


def build_pipeline(persona: Persona, deps: PipelineDeps) -> list[Step]:
    """Shared steps with archetype and knowledge steps slotted in where they apply."""
    module = persona.module
    knowledge = persona.core.content_mode == "knowledge"

    steps: list[Step] = [Observe(deps), Reflect(deps), Plan(deps)]
    # Plan gates: reject a plan before spending anything on generation.
    if isinstance(module, EmbodiedModule):
        steps.append(ContinuityCheck(deps))
    if isinstance(module, FacelessModule):
        steps.append(TopicDedup(deps))
    if knowledge:
        steps.append(KnowledgeResearch(deps))

    steps.append(BuildSpec(deps))
    # Spec injection: enforce identity after the LLM wrote the spec.
    if isinstance(module, EmbodiedModule):
        steps.append(IdentityInjection(deps))
    if isinstance(module, PartialModule):
        steps.append(SignatureInjection(deps))

    steps += [Generate(deps), Critique(deps)]
    if knowledge:
        steps.append(FactCheckGate(deps))
    steps.append(SubmitForReview(deps))
    return steps


async def run_pipeline(
    steps: list[Step], ctx: PipelineContext, max_retries: int = MAX_RETRIES
) -> PipelineResult:
    """Run steps in order, rewinding on Rewind (up to max_retries) and stopping on Drop.

    StepFailed propagates: it signals a bug or bad output that retrying won't fix.
    """
    handle = ctx.persona.core.handle
    index = 0
    while index < len(steps):
        try:
            ctx = await steps[index].run(ctx)
            index += 1
        except Rewind as rewind:
            if ctx.retries >= max_retries:
                reason = f"max retries ({max_retries}) reached; last: {rewind.reason}"
                return _dropped(handle, rewind.ctx, reason)
            index = _index_of(steps, rewind.to)
            ctx = rewind.ctx.model_copy(
                update={
                    "retries": ctx.retries + 1,
                    "feedback": (*ctx.feedback, rewind.reason),
                }
            )
            logger.info("@%s retry %d: %s", handle, ctx.retries, rewind.reason)
        except Drop as drop:
            return _dropped(handle, drop.ctx, drop.reason)
    return PipelineResult(status="submitted", context=ctx)


def _index_of(steps: list[Step], step_type: type[Step]) -> int:
    for index, step in enumerate(steps):
        if isinstance(step, step_type):
            return index
    raise StepFailed(f"cannot rewind to {step_type.__name__}: not in this pipeline")


def _dropped(handle: str, ctx: PipelineContext, reason: str) -> PipelineResult:
    logger.warning("@%s post dropped: %s", handle, reason)
    return PipelineResult(status="dropped", context=ctx, reason=reason)
