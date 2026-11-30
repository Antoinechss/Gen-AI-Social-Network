"""Activity that tags a run's paid calls with their outcome."""

from collections.abc import Awaitable, Callable
from typing import Any

from temporalio import activity

from genai_social.agents.reasoning.ports import PipelineDeps, WorkflowRef
from genai_social.agents.workflows.models import TagOutcomeInput


class CostActivities:
    def __init__(self, deps: PipelineDeps) -> None:
        self._deps = deps

    def all(self) -> list[Callable[..., Awaitable[Any]]]:
        return [self.tag_outcome]

    @activity.defn(name="costs_tag_outcome")
    async def tag_outcome(self, request: TagOutcomeInput) -> int:
        """Tags the calls of the run that this activity belongs to. Idempotent."""
        info = activity.info()
        if not (info.workflow_id and info.workflow_run_id):
            return 0
        run = WorkflowRef(info.workflow_id, info.workflow_run_id)
        return await self._deps.costs.tag_outcome(run, request.outcome)
