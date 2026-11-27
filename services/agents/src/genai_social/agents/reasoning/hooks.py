"""Hooks run when an admin approves or rejects a post submitted for review."""

from genai_social.agents.reasoning.archetype_steps import LogLifeEvent
from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.schemas.archetypes import EmbodiedModule
from genai_social.agents.schemas.loop import PublishRequest
from genai_social.agents.schemas.persona import Persona


def _check_owner(request: PublishRequest, persona: Persona) -> None:
    if request.persona_id != persona.core.id:
        raise ValueError(
            f"request belongs to persona {request.persona_id}, not @{persona.core.handle}"
        )


async def on_post_approved(
    request: PublishRequest, persona: Persona, deps: PipelineDeps
) -> None:
    """Store the published post and, for embodied personas, log it as a life event."""
    _check_owner(request, persona)
    await deps.memory.record_post(request.model_copy(update={"status": "approved"}))
    if isinstance(persona.module, EmbodiedModule):
        ctx = PipelineContext(persona=persona, plan=request.plan)
        await LogLifeEvent(deps).run(ctx)


async def on_post_rejected(
    request: PublishRequest, persona: Persona, deps: PipelineDeps, reason: str
) -> None:
    """Record why the post was rejected so future plans can avoid it. Nothing else."""
    _check_owner(request, persona)
    plan = request.plan
    await deps.memory.record_review_feedback(
        persona.core.id,
        f"Post on {plan.topic!r} ({plan.angle}) was rejected: {reason}",
    )
