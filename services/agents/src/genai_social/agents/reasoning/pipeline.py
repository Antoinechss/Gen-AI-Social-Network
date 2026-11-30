"""Assemble and run the posting pipeline for one persona.

`step_names` decides which steps run; `build_pipeline` turns them into local steps,
and the Temporal workflow turns them into activities. Both run through
`run_pipeline`, so ordering and rewind/retry logic live in one place.
"""

import logging
from collections.abc import Callable
from typing import Any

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
    StepName,
)
from genai_social.agents.reasoning.drafting_steps import (
    DraftText,
    FactCheck,
    MediaCritique,
    TextCritique,
    WriteSpec,
)
from genai_social.agents.reasoning.ports import PipelineDeps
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
from genai_social.agents.schemas.archetypes import (
    EmbodiedModule,
    FacelessModule,
    PartialModule,
)
from genai_social.agents.schemas.persona import Persona

logger = logging.getLogger(__name__)

MAX_RETRIES = 2

LOCAL_STEPS: dict[StepName, Callable[[], Step]] = {
    "IdentityInjection": IdentityInjection,
    "SignatureInjection": SignatureInjection,
}
"""Steps without I/O: run in-process (and inside the workflow, not as activities)."""

IO_STEPS: dict[StepName, Callable[[PipelineDeps], Step]] = {
    "Observe": Observe,
    "Reflect": Reflect,
    "Plan": Plan,
    "ContinuityCheck": ContinuityCheck,
    "TopicDedup": TopicDedup,
    "KnowledgeResearch": KnowledgeResearch,
    "BuildSpec": BuildSpec,
    "Generate": Generate,
    "Critique": Critique,
    "FactCheckGate": FactCheckGate,
    "SubmitForReview": SubmitForReview,
    "GroundedResearch": GroundedResearch,
    "DraftText": DraftText,
    "FactCheck": FactCheck,
    "WriteSpec": WriteSpec,
    "TextCritique": TextCritique,
    "MediaCritique": MediaCritique,
}


def step_names(persona: Persona, *, checks_before_media: bool = True) -> list[StepName]:
    """Shared steps with archetype and knowledge steps slotted in where they apply.

    Everything that can be checked without the media is checked before paying for it:
    words first, then the spec. `checks_before_media=False` is the order of runs that
    started before that (workflow.patched): keep it until none are left.
    """
    if not checks_before_media:
        return _media_first_step_names(persona)
    module = persona.module
    knowledge = persona.core.content_mode == "knowledge"

    names: list[StepName] = ["Observe", "Reflect", "Plan"]
    if isinstance(module, EmbodiedModule):
        names.append("ContinuityCheck")
    if isinstance(module, FacelessModule):
        names.append("TopicDedup")
    if knowledge:
        names.append("GroundedResearch")
    names.append("DraftText")
    if knowledge:
        names.append("FactCheck")
    # The words are final from here: the (frontier) spec is only written for them.
    names.append("WriteSpec")
    if isinstance(module, EmbodiedModule):
        names.append("IdentityInjection")
    if isinstance(module, PartialModule):
        names.append("SignatureInjection")
    names += ["TextCritique", "Generate", "MediaCritique", "SubmitForReview"]
    return names


def _media_first_step_names(persona: Persona) -> list[StepName]:
    module = persona.module
    knowledge = persona.core.content_mode == "knowledge"

    names: list[StepName] = ["Observe", "Reflect", "Plan"]
    # Plan gates: reject a plan before spending anything on generation.
    if isinstance(module, EmbodiedModule):
        names.append("ContinuityCheck")
    if isinstance(module, FacelessModule):
        names.append("TopicDedup")
    if knowledge:
        names.append("KnowledgeResearch")

    names.append("BuildSpec")
    # Spec injection: enforce identity after the LLM wrote the spec.
    if isinstance(module, EmbodiedModule):
        names.append("IdentityInjection")
    if isinstance(module, PartialModule):
        names.append("SignatureInjection")

    names += ["Generate", "Critique"]
    if knowledge:
        names.append("FactCheckGate")
    names.append("SubmitForReview")
    return names


def build_pipeline(
    persona: Persona, deps: PipelineDeps, *, checks_before_media: bool = True
) -> list[Step]:
    names = step_names(persona, checks_before_media=checks_before_media)
    return [
        LOCAL_STEPS[name]() if name in LOCAL_STEPS else IO_STEPS[name](deps)
        for name in names
    ]


async def run_pipeline(
    steps: list[Step],
    ctx: PipelineContext,
    max_retries: int = MAX_RETRIES,
    log: logging.Logger | logging.LoggerAdapter[Any] = logger,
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
                return _dropped(log, handle, rewind.ctx, reason)
            index = _index_of(steps, rewind.to)
            ctx = rewind.ctx.model_copy(
                update={
                    "retries": ctx.retries + 1,
                    "feedback": (*ctx.feedback, rewind.reason),
                }
            )
            log.info("@%s retry %d: %s", handle, ctx.retries, rewind.reason)
        except Drop as drop:
            return _dropped(log, handle, drop.ctx, drop.reason)
    return PipelineResult(status="submitted", context=ctx)


def _index_of(steps: list[Step], name: StepName) -> int:
    for index, step in enumerate(steps):
        if step.name == name:
            return index
    raise StepFailed(f"cannot rewind to {name}: not in this pipeline")


def _dropped(
    log: logging.Logger | logging.LoggerAdapter[Any],
    handle: str,
    ctx: PipelineContext,
    reason: str,
) -> PipelineResult:
    log.warning("@%s post dropped: %s", handle, reason)
    return PipelineResult(status="dropped", context=ctx, reason=reason)
