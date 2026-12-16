"""The activity of EntitledPostsWorkflow: starts the post runs that spawned genials are due
for (ADR 0043)."""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import datetime
from typing import Any

from temporalio import activity
from temporalio.client import Client, WorkflowExecutionStatus
from temporalio.common import WorkflowIDConflictPolicy, WorkflowIDReusePolicy
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.service import RPCError, RPCStatusCode

from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.workflows.post_workflow import PostWorkflow
from genai_social.entitlements import Standing, due
from genai_social.places.timezones import home_zone

logger = logging.getLogger(__name__)


def post_workflow_id(handle: str) -> str:
    """The workflow id of a spawned genial's post run: one at a time, like the schedules'
    overlap policy (a run waiting for review blocks the next)."""
    return f"post-{handle}"


class EntitlementActivities:
    def __init__(self, deps: PipelineDeps, *, enabled: bool = False) -> None:
        """`enabled`: GENAI_SCHEDULES_ENABLED. Off, nothing is started (a spawned genial's
        posts are as paused as the house genials' schedules)."""
        self._deps = deps
        self._enabled = enabled

    def all(self) -> list[Callable[..., Awaitable[Any]]]:
        return [self.start_due]

    @activity.defn(name="entitled_start_due")
    async def start_due(self) -> list[str]:
        """Start a post run for each live spawned genial that is due. Returns their handles."""
        entitlements = self._deps.entitlements
        if not self._enabled or entitlements is None:
            return []
        now = self._deps.clock()
        client = activity.client()
        queue = activity.info().task_queue
        started: list[str] = []
        stops = self._deps.post_stops
        for persona_id in await entitlements.live():
            if stops is not None and await stops.is_stopped(persona_id):
                continue
            persona = await self._deps.personas.get(persona_id)
            standing = await entitlements.standing(persona_id, now)
            window = persona.core.posting_cadence.active_hours_utc
            workflow_id = post_workflow_id(persona.core.handle)
            standing = await _after_last_run(client, workflow_id, standing)
            # The window is in the genial's local time, from its home city.
            if not due(standing, now.astimezone(home_zone(persona)), window):
                continue
            try:
                await client.start_workflow(
                    PostWorkflow.run,
                    persona_id,
                    id=workflow_id,
                    task_queue=queue,  # the queue this worker listens on
                    id_conflict_policy=WorkflowIDConflictPolicy.FAIL,
                    id_reuse_policy=WorkflowIDReusePolicy.ALLOW_DUPLICATE,
                )
            except WorkflowAlreadyStartedError:
                continue  # one is running or waiting for review: they never stack
            started.append(persona.core.handle)
            logger.info("@%s is due: a post run started", persona.core.handle)
        return started


async def _after_last_run(
    client: Client, workflow_id: str, standing: Standing
) -> Standing:
    """A run that ended without claiming (it failed early) must not be started again at
    the next tick: the genial's last try is also when its last run ended."""
    try:
        description = await client.get_workflow_handle(workflow_id).describe()
    except RPCError as exc:
        if exc.status != RPCStatusCode.NOT_FOUND:
            raise
        return standing
    if description.status == WorkflowExecutionStatus.RUNNING:
        return replace(standing, left=0)
    closed: datetime | None = description.close_time
    if closed is not None and (standing.last_try is None or closed > standing.last_try):
        return replace(standing, last_try=closed)
    return standing
