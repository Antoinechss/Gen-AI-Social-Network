"""Activities for ReflectionWorkflow, bound to the worker-level PipelineDeps."""

from collections.abc import Awaitable, Callable
from typing import Any

from temporalio import activity

from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.reasoning.signals import quality_signals
from genai_social.agents.reasoning.steps import persona_system_prompt
from genai_social.agents.schemas.archetypes import EmbodiedModule
from genai_social.agents.schemas.engagement import (
    EMBODIED_CONTEXT_KEY,
    DailyReflection,
)
from genai_social.agents.workflows.common import step_failed_is_non_retryable
from genai_social.agents.workflows.models import (
    DayDigest,
    DraftReflectionInput,
    GatherDayInput,
    StoreReflectionInput,
)


class ReflectionActivities:
    def __init__(self, deps: PipelineDeps) -> None:
        self._deps = deps

    def all(self) -> list[Callable[..., Awaitable[Any]]]:
        return [
            self.gather_day,
            self.draft_daily_reflection,
            self.store_daily_reflection,
        ]

    @activity.defn(name="reflection_gather_day")
    async def gather_day(self, request: GatherDayInput) -> DayDigest:
        persona_id, since = request.persona.core.id, request.since
        memory = self._deps.memory
        with step_failed_is_non_retryable():
            observation = await self._deps.platform.observe(persona_id)
            feedback = await memory.review_feedback_since(persona_id, since)
            replies = await memory.replies_since(persona_id, since)
            embodied = isinstance(request.persona.module, EmbodiedModule)
            events = await memory.life_events(persona_id) if embodied else ()
        return DayDigest(
            since=since,
            posts=tuple(p for p in observation.recent_posts if p.published_at >= since),
            top_comments=tuple(
                c for c in observation.top_comments if c.created_at >= since
            ),
            review_feedback=feedback,
            replies=replies,
            life_events=events,
        )

    @activity.defn(name="reflection_draft")
    async def draft_daily_reflection(
        self, request: DraftReflectionInput
    ) -> DailyReflection:
        persona = request.persona
        embodied = isinstance(persona.module, EmbodiedModule)
        timeline = (
            "Summarise what happened in your character's life today in life_timeline_summary."
            if embodied
            else "Leave life_timeline_summary null."
        )
        with step_failed_is_non_retryable():
            reflection = await self._deps.llm.generate(
                persona=persona,
                step="DailyReflection",
                tier="mid",
                system=persona_system_prompt(persona),
                prompt=(
                    "Reflect on your last 24 hours: posts, comments, reviewer feedback "
                    f"and your replies. {timeline} In what_worked and what_failed, "
                    "weigh saves first, then the like ratio.\n"
                    f"{quality_signals(request.digest.posts)}\n"
                    f"Digest (JSON):\n{request.digest.model_dump_json()}"
                ),
                output_type=DailyReflection,
                validation_context={EMBODIED_CONTEXT_KEY: embodied},
            )
        if not embodied and reflection.life_timeline_summary is not None:
            reflection = reflection.model_copy(update={"life_timeline_summary": None})
        return reflection

    @activity.defn(name="reflection_store")
    async def store_daily_reflection(self, request: StoreReflectionInput) -> None:
        with step_failed_is_non_retryable():
            await self._deps.memory.store_daily_reflection(
                request.persona_id, request.reflection, request.at
            )
