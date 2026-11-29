"""MetricsWorkflow: one snapshot of every published post's real engagement."""

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from genai_social.agents.workflows.common import call
    from genai_social.agents.workflows.metrics_activities import MetricsActivities
    from genai_social.agents.workflows.models import CaptureMetricsInput, MetricsResult


@workflow.defn
class MetricsWorkflow:
    @workflow.run
    async def run(self) -> MetricsResult:
        # Chosen here, not in the activity, so every attempt writes the same snapshot.
        at = workflow.now()
        snapshots = await call(
            MetricsActivities.capture_metrics, CaptureMetricsInput(at=at)
        )
        return MetricsResult(captured_at=at, snapshots=snapshots)
