"""MediaSyncWorkflow: keeps the public bucket to exactly published posts' files."""

from datetime import timedelta

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from genai_social.agents.reasoning.ports import MediaSyncResult
    from genai_social.agents.workflows.common import DEFAULT_RETRY
    from genai_social.agents.workflows.media_sync_activities import MediaSyncActivities

SYNC_TIMEOUT = timedelta(minutes=15)
"""Long enough to publish everything after a migration."""


@workflow.defn
class MediaSyncWorkflow:
    @workflow.run
    async def run(self) -> MediaSyncResult:
        return await workflow.execute_activity_method(
            MediaSyncActivities.sync,
            start_to_close_timeout=SYNC_TIMEOUT,
            retry_policy=DEFAULT_RETRY,
        )
