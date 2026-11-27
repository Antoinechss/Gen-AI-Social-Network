"""ReflectionWorkflow: daily reflection over the persona's last 24 hours."""

from datetime import timedelta
from uuid import UUID

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from genai_social.agents.schemas.engagement import DailyReflection
    from genai_social.agents.workflows.activities import PostingActivities
    from genai_social.agents.workflows.common import call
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
    async def run(self, persona_id: UUID) -> DailyReflection:
        now = workflow.now()
        persona = await call(PostingActivities.load_persona, persona_id)
        digest = await call(
            ReflectionActivities.gather_day,
            GatherDayInput(persona=persona, since=now - LOOKBACK),
        )
        reflection = await call(
            ReflectionActivities.draft_daily_reflection,
            DraftReflectionInput(persona=persona, digest=digest),
        )
        await call(
            ReflectionActivities.store_daily_reflection,
            StoreReflectionInput(persona_id=persona_id, reflection=reflection, at=now),
        )
        return reflection
