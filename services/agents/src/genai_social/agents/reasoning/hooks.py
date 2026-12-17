"""Hooks run when an admin approves or rejects a post submitted for review.

They run inside the on_post_approved / on_post_rejected activities (never in
workflow code). Every write is idempotent per request_id (platform review, memory
post, life event), so a retried hook changes nothing the second time.
"""

import asyncio
import logging
from datetime import UTC, date, datetime
from uuid import UUID

from genai_social.agents.reasoning.archetype_steps import LogLifeEvent
from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.novelty import BEAT_KEY
from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.reasoning.storyline import published
from genai_social.agents.schemas.loop import PostPlan, PublishRequest
from genai_social.agents.schemas.memory import NewEvent
from genai_social.agents.schemas.persona import Persona

logger = logging.getLogger(__name__)

PUBLISH_MEDIA_TIMEOUT_S = 60
"""Within the hook's activity timeout, with room for the rest of it."""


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


async def _make_public(media_uri: str, deps: PipelineDeps) -> None:
    """A failure never undoes or blocks the approval: the post shows a placeholder
    until the next media sync."""
    try:
        async with asyncio.timeout(PUBLISH_MEDIA_TIMEOUT_S):
            await deps.public_media.publish(media_uri)
    except Exception as exc:  # noqa: BLE001
        logger.error("media not public yet (%s): %s", media_uri, exc)


async def _remember(deps: PipelineDeps, persona: Persona, event: NewEvent) -> None:
    """Add an event to the layered memory. Never fails the hook."""
    if deps.story is None:
        return
    try:
        await deps.story.add_event(persona.core.id, event)
    except Exception:
        logger.warning("couldn't remember %r", event.key, exc_info=True)


async def _advance_story(
    deps: PipelineDeps,
    persona: Persona,
    plan: PostPlan,
    reason: str,
    *,
    today: date,
    nudged: bool,
    shown: tuple[str, ...],
    said: str,
) -> None:
    """A post is canon once published: what it served leaves the story, and what a nudge
    brought in stays to be come back to. Pending and rejected posts never move it. Never
    fails the hook."""
    if deps.story is None:
        return
    try:
        version = await deps.story.story_state(persona.core.id)
        if version is not None:
            await deps.story.save_story_state(
                persona.core.id,
                published(
                    version.state,
                    plan,
                    today,
                    nudged=nudged,
                    shown=shown,
                    said=said,
                ),
                "post_published",
                reason,
                # What it was made from, so a later deletion still marks it stale.
                version.sources,
            )
    except Exception:
        logger.warning("couldn't move the story", exc_info=True)


async def on_post_approved(
    request: PublishRequest,
    persona: Persona,
    deps: PipelineDeps,
    at: datetime | None = None,
) -> None:
    """Publish the post on the platform, store it in memory and, for embodied
    personas, log it as a life event."""
    _check_owner(request, persona)
    if (post_id := _platform_post_id(request)) is not None:
        await deps.platform.publish_post(post_id)
        for uri in (request.media_uri, *request.more_media_uris):
            await _make_public(uri, deps)
    await deps.memory.record_post(request.model_copy(update={"status": "approved"}))
    await _nudges_used(deps, request, at or datetime.now(UTC))
    plan = request.plan
    await _remember(
        deps,
        persona,
        NewEvent(
            kind="post_published",
            text=(
                f"Published a post about {plan.topic}: {plan.angle} "
                f"{BEAT_KEY}{plan.beat}]"
            ),
            at=at or datetime.now(UTC),
            # The second ref, the idea it took up, is what the next plans count.
            refs=tuple(i for i in (request.request_id, request.idea_id) if i),
            key=f"published:{request.request_id}" if request.request_id else None,
        ),
    )
    await _advance_story(
        deps,
        persona,
        plan,
        f"published a post about {plan.topic}",
        today=(at or deps.clock()).date(),
        # In `soft` mode the plan may have ignored it: nothing came into the story.
        nudged=bool(request.nudge_ids) and deps.nudge_mode == "always",
        shown=request.shown,
        said=request.said,
    )
    ctx = PipelineContext(persona=persona, plan=request.plan, publish_request=request)
    await LogLifeEvent(deps).run(ctx)


async def _nudges_used(
    deps: PipelineDeps, request: PublishRequest, at: datetime
) -> None:
    """The post is published: the nudges it follows are spent. A failure never fails the
    publication; the nudge would only be followed once more."""
    store = deps.nudges
    if store is None or not request.nudge_ids:
        return
    try:
        await store.mark_used(list(request.nudge_ids), at)
    except Exception:
        logger.warning("could not mark the nudges used", exc_info=True)


async def on_post_rejected(
    request: PublishRequest,
    persona: Persona,
    deps: PipelineDeps,
    reason: str,
    at: datetime | None = None,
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
    await _remember(
        deps,
        persona,
        NewEvent(
            kind="post_rejected",
            text=(
                f"Not published: the post about {plan.topic!r} ({plan.angle}) was "
                f"rejected: {reason}"
            ),
            at=at or datetime.now(UTC),
            refs=(request.request_id,) if request.request_id else (),
            key=f"rejected:{request.request_id}" if request.request_id else None,
        ),
    )
