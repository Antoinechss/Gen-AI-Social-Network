"""Hooks run when an admin approves or rejects a post submitted for review.

They run inside the on_post_approved / on_post_rejected activities (never in
workflow code). Every write is idempotent per request_id (platform review, memory
post, life event), so a retried hook changes nothing the second time.
"""

import logging
from uuid import UUID

from genai_social.agents.reasoning.archetype_steps import LogLifeEvent
from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.schemas.archetypes import EmbodiedModule
from genai_social.agents.schemas.loop import PublishRequest
from genai_social.agents.schemas.persona import Persona

logger = logging.getLogger(__name__)


def _check_owner(request: PublishRequest, persona: Persona) -> None:
    if request.persona_id != persona.core.id:
        raise ValueError(
            f"request belongs to persona {request.persona_id}, not @{persona.core.handle}"
        )


def _platform_post_id(request: PublishRequest) -> UUID | None:
    """The platform post to update; None for requests submitted before request_id
    existed (no platform post was ever stored for them)."""
    if request.request_id is None:
        logger.warning(
            "request of persona %s has no request_id; no platform post to update",
            request.persona_id,
        )
    return request.request_id


async def on_post_approved(
    request: PublishRequest, persona: Persona, deps: PipelineDeps
) -> None:
    """Publish the post on the platform, store it in memory and, for embodied
    personas, log it as a life event."""
    _check_owner(request, persona)
    if (post_id := _platform_post_id(request)) is not None:
        await deps.platform.publish_post(post_id)
    await deps.memory.record_post(request.model_copy(update={"status": "approved"}))
    if isinstance(persona.module, EmbodiedModule):
        ctx = PipelineContext(
            persona=persona, plan=request.plan, publish_request=request
        )
        await LogLifeEvent(deps).run(ctx)


async def on_post_rejected(
    request: PublishRequest, persona: Persona, deps: PipelineDeps, reason: str
) -> None:
    """Mark the post rejected on the platform and record why, so future plans can
    avoid it."""
    _check_owner(request, persona)
    if (post_id := _platform_post_id(request)) is not None:
        await deps.platform.mark_rejected(post_id, reason)
    plan = request.plan
    await deps.memory.record_review_feedback(
        persona.core.id,
        f"Post on {plan.topic!r} ({plan.angle}) was rejected: {reason}",
    )
