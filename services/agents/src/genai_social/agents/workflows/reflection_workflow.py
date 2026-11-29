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
        DraftReflectionInput,
        GatherDayInput,
        StoreReflectionInput,
    )
    from genai_social.agents.workflows.reflection_activities import ReflectionActivities

LOOKBACK = timedelta(hours=24)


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
        return reflection
