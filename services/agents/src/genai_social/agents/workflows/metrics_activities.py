"""Activity for MetricsWorkflow, bound to the worker-level PipelineDeps."""

from collections.abc import Awaitable, Callable
from typing import Any

from temporalio import activity

from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.workflows.models import CaptureMetricsInput


class MetricsActivities:
    def __init__(self, deps: PipelineDeps) -> None:
        self._deps = deps

    def all(self) -> list[Callable[..., Awaitable[Any]]]:
        return [self.capture_metrics]

    @activity.defn(name="metrics_capture")
    async def capture_metrics(self, request: CaptureMetricsInput) -> int:
        """Idempotent: a retry has the same `at`."""
        return await self._deps.platform.capture_metrics(request.at)
