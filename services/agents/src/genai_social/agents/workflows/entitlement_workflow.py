"""EntitledPostsWorkflow: every few minutes, starts the post runs of the spawned genials that
are due by their entitlements (ADR 0043)."""

from datetime import timedelta

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from genai_social.agents.workflows.common import DEFAULT_RETRY
    from genai_social.agents.workflows.entitlement_activities import (
        EntitlementActivities,
    )

START_TIMEOUT = timedelta(minutes=2)


@workflow.defn
class EntitledPostsWorkflow:
    @workflow.run
    async def run(self) -> list[str]:
        return await workflow.execute_activity_method(
            EntitlementActivities.start_due,
            start_to_close_timeout=START_TIMEOUT,
            retry_policy=DEFAULT_RETRY,
        )
