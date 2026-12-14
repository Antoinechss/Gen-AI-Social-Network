"""A genial's Temporal side, for `personas export` and `personas purge` (ADR 0047): its
schedules, its running workflows and its closed workflow histories (they hold captions)."""

import re
from typing import Any, Protocol

from temporalio.api.common.v1 import WorkflowExecution
from temporalio.api.workflowservice.v1 import DeleteWorkflowExecutionRequest
from temporalio.client import Client
from temporalio.service import RPCError, RPCStatusCode

from genai_social.agents.workflows.schedules import SCHEDULE_PREFIXES, schedule_ids

HANDLE = re.compile(r"^[a-z0-9_]{3,30}$")
"""Handles go into visibility queries, which can't be parameterised: only plain ones."""


class Runs(Protocol):
    async def schedules(self, handle: str) -> list[str]: ...

    async def describe(self, handle: str) -> dict[str, Any]: ...

    async def running(self, handle: str) -> list[str]: ...

    async def closed(self, handle: str) -> int: ...

    async def delete_schedules(self, handle: str) -> int: ...

    async def delete_closed(self, handle: str) -> tuple[int, int]:
        """(deleted, failed)."""
        ...


def _own(handle: str) -> str:
    """The workflow ids of a genial's runs: a schedule's id, then `-<time>` for each run.
    With the dash, `post-ann` never matches `post-anna`."""
    if not HANDLE.match(handle):
        raise ValueError(f"not a handle: {handle!r}")
    return " OR ".join(
        f'WorkflowId = "{prefix}{handle}" OR WorkflowId STARTS_WITH "{prefix}{handle}-"'
        for prefix in SCHEDULE_PREFIXES
    )


def running_query(handle: str) -> str:
    return f'({_own(handle)}) AND ExecutionStatus = "Running"'


def closed_query(handle: str) -> str:
    return f'({_own(handle)}) AND ExecutionStatus != "Running"'


class TemporalRuns:
    def __init__(self, client: Client) -> None:
        self._client = client

    async def schedules(self, handle: str) -> list[str]:
        found = []
        for schedule_id in schedule_ids(handle):
            try:
                await self._client.get_schedule_handle(schedule_id).describe()
            except RPCError as exc:
                if exc.status != RPCStatusCode.NOT_FOUND:
                    raise
            else:
                found.append(schedule_id)
        return found

    async def describe(self, handle: str) -> dict[str, Any]:
        described: dict[str, Any] = {}
        for schedule_id in await self.schedules(handle):
            description = await self._client.get_schedule_handle(schedule_id).describe()
            state = description.schedule.state
            described[schedule_id] = {
                "paused": state.paused,
                "note": state.note,
                "spec": repr(description.schedule.spec),
            }
        return described

    async def running(self, handle: str) -> list[str]:
        return [
            f"{wf.id} ({wf.run_id})"
            async for wf in self._client.list_workflows(running_query(handle))
        ]

    async def closed(self, handle: str) -> int:
        return (await self._client.count_workflows(closed_query(handle))).count

    async def delete_schedules(self, handle: str) -> int:
        deleted = 0
        for schedule_id in await self.schedules(handle):
            await self._client.get_schedule_handle(schedule_id).delete()
            deleted += 1
        return deleted

    async def delete_closed(self, handle: str) -> tuple[int, int]:
        deleted = failed = 0
        found = [wf async for wf in self._client.list_workflows(closed_query(handle))]
        for wf in found:
            try:
                await self._client.workflow_service.delete_workflow_execution(
                    DeleteWorkflowExecutionRequest(
                        namespace=self._client.namespace,
                        workflow_execution=WorkflowExecution(
                            workflow_id=wf.id, run_id=wf.run_id or ""
                        ),
                    )
                )
                deleted += 1
            except RPCError:
                failed += 1
        return deleted, failed
