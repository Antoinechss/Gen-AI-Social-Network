"""MetricsWorkflow: one snapshot of every published post's real engagement, then
retention of the old ones."""

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from genai_social.agents.workflows.common import call
    from genai_social.agents.workflows.metrics_activities import MetricsActivities
    from genai_social.agents.workflows.models import MetricsInput, MetricsResult


@workflow.defn
class MetricsWorkflow:
    @workflow.run
    async def run(self) -> MetricsResult:
        # Chosen here, not in the activity, so every attempt writes the same snapshot.
        request = MetricsInput(at=workflow.now())
        snapshots = await call(MetricsActivities.capture_metrics, request)
        # Separate, so a retention failure doesn't repeat or lose the capture.
        pruned = await call(MetricsActivities.prune_metrics, request)
        return MetricsResult(captured_at=request.at, snapshots=snapshots, pruned=pruned)
