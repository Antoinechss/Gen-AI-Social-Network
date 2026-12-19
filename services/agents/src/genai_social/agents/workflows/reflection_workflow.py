"""ReflectionWorkflow: daily reflection over the persona's last 24 hours."""

from datetime import timedelta
from uuid import UUID

from temporalio import workflow
from temporalio.exceptions import ActivityError

with workflow.unsafe.imports_passed_through():
    from genai_social.agents.schemas.engagement import DailyReflection
    from genai_social.agents.workflows.activities import PostingActivities
    from genai_social.agents.workflows.common import call, skipped_for_budget
    from genai_social.agents.workflows.models import (
        CompressWeekInput,
        DraftReflectionInput,
        GatherDayInput,
        RememberDayInput,
        StoreReflectionInput,
        UpdateStoryInput,
    )
    from genai_social.agents.workflows.reflection_activities import ReflectionActivities

LOOKBACK = timedelta(hours=24)
STORY_PATCH = "storyline-engine"
"""workflow.patched() id: before it, the reflection didn't update the story."""
MEMORY_PATCH = "reflection-v2"
"""workflow.patched() id: before it, a reflection wrote no day summary, signals, notes on
commenters or chapter summary."""


@workflow.defn
class ReflectionWorkflow:
    @workflow.run
    async def run(self, persona_id: UUID) -> DailyReflection | None:
        """The stored reflection, or None if it was skipped (daily budget)."""
        now = workflow.now()
        persona = await call(PostingActivities.load_persona, persona_id)
        digest = await call(
            ReflectionActivities.gather_day,
            GatherDayInput(persona=persona, since=now - LOOKBACK),
        )
        try:
            reflection = await call(
                ReflectionActivities.draft_daily_reflection,
                DraftReflectionInput(persona=persona, digest=digest),
            )
        except ActivityError as exc:
            if (reason := skipped_for_budget(exc)) is None:
                raise
            workflow.logger.warning(
                "@%s daily reflection skipped: %s", persona.core.handle, reason
            )
            return None
        await call(
            ReflectionActivities.store_daily_reflection,
            StoreReflectionInput(persona_id=persona_id, reflection=reflection, at=now),
        )
        if workflow.patched(MEMORY_PATCH):
            try:  # retried by the policy; if it still fails, the day goes on without it
                await call(
                    ReflectionActivities.remember_day,
                    RememberDayInput(
                        persona_id=persona_id,
                        reflection=reflection,
                        comments=digest.new_comments,
                        event_ids=tuple(e.event_id for e in digest.events),
                        at=now,
                        persona=persona,
                    ),
                )
            except ActivityError:
                workflow.logger.warning(
                    "@%s couldn't remember the day", persona.core.handle, exc_info=True
                )
            if workflow.patched(STORY_PATCH):
                try:  # their own arcs, no approval: a failure only means no update today
                    await call(
                        ReflectionActivities.update_story,
                        UpdateStoryInput(persona=persona, at=now),
                    )
                except ActivityError:
                    workflow.logger.warning(
                        "@%s story not updated", persona.core.handle, exc_info=True
                    )
            try:
                await call(
                    ReflectionActivities.compress_week,
                    CompressWeekInput(persona=persona, at=now),
                )
            except ActivityError as exc:
                if (reason := skipped_for_budget(exc)) is None:
                    raise
                workflow.logger.warning(
                    "@%s weekly summary skipped: %s", persona.core.handle, reason
                )
        return reflection
