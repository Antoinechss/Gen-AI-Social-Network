"""Activity that tags a run's paid calls with their outcome."""

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from temporalio import activity

from genai_social.agents.reasoning.ports import PipelineDeps, WorkflowRef
from genai_social.agents.workflows.models import TagOutcomeInput

logger = logging.getLogger(__name__)


class CostActivities:
    def __init__(self, deps: PipelineDeps) -> None:
        self._deps = deps

    def all(self) -> list[Callable[..., Awaitable[Any]]]:
        return [self.tag_outcome]

    @activity.defn(name="costs_tag_outcome")
    async def tag_outcome(self, request: TagOutcomeInput) -> int:
        """Tags the calls of the run that this activity belongs to, and gives back the post it
        claimed if it didn't publish. Idempotent."""
        info = activity.info()
        if not (info.workflow_id and info.workflow_run_id):
            return 0
        run = WorkflowRef(info.workflow_id, info.workflow_run_id)
        if self._deps.nudges is not None:
            try:  # a nudge this run held and did not post waits again
                await self._deps.nudges.release(
                    f"{info.workflow_id}/{info.workflow_run_id}"
                )
            except Exception:
                logger.warning("could not release the nudges", exc_info=True)
        tagged = await self._deps.costs.tag_outcome(run, request.outcome)
        entitlements = self._deps.entitlements
        if entitlements is not None and request.outcome != "published":
            # A run that ends unpublished gives back the post it claimed (ADR 0043).
            key = f"{info.workflow_id}/{info.workflow_run_id}"
            await entitlements.release(key, self._deps.clock())
        stops = self._deps.post_stops
        if (
            stops is not None
            and request.outcome == "dropped"
            and info.workflow_id.startswith("post-")
            and await stops.after_drop(info.workflow_run_id, self._deps.clock())
        ):
            activity.logger.warning(
                "%s: posts stopped after several dropped in a row", info.workflow_id
            )
        return tagged
