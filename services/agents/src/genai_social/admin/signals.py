"""Write side of the admin tool: the decision goes to the waiting PostWorkflow run
as its existing `review` signal. The workflow's hooks then publish or reject."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Protocol

from temporalio.client import Client, ScheduleHandle
from temporalio.service import RPCError, RPCStatusCode

from genai_social.agents.reasoning.ports import WorkflowRef
from genai_social.agents.workflows.models import ReviewDecision
from genai_social.agents.workflows.post_workflow import PostWorkflow
from genai_social.agents.workflows.schedules import ADMIN_PAUSE_NOTE, schedule_ids


class SignalFailed(Exception):
    """The run could not be signalled, e.g. it already finished."""


class ReviewSignaller(Protocol):
    async def send(self, workflow: WorkflowRef, decision: ReviewDecision) -> None: ...


class TemporalReviewSignaller:
    """Signals the exact run (not just the workflow id, which runs can share).
    Connects on first use, so the tool starts even if Temporal is down."""

    def __init__(self, connect: Callable[[], Awaitable[Client]]) -> None:
        self._connect = connect
        self._client: Client | None = None
        self._lock = asyncio.Lock()

    async def _get_client(self) -> Client:
        async with self._lock:
            if self._client is None:
                self._client = await self._connect()
            return self._client

    async def send(self, workflow: WorkflowRef, decision: ReviewDecision) -> None:
        client = await self._get_client()
        handle = client.get_workflow_handle(
            workflow.workflow_id, run_id=workflow.run_id
        )
        try:
            await handle.signal(PostWorkflow.review, decision)
        except RPCError as exc:
            raise SignalFailed(
                f"could not signal {workflow.workflow_id} ({workflow.run_id}): "
                f"{exc.message}"
            ) from exc


class ScheduleSwitch(Protocol):
    async def pause(self, handle: str) -> None:
        """Raises SignalFailed."""
        ...

    async def resume(self, handle: str, status: str) -> None:
        """Let the agent's schedules run again, unless something else keeps them
        paused (its persona's status, or GENAI_SCHEDULES_ENABLED). Raises
        SignalFailed."""
        ...


class TemporalScheduleSwitch:
    """Pauses and resumes an agent's three schedules. Runs already started, such as a
    post waiting for review, aren't touched."""

    def __init__(
        self,
        connect: Callable[[], Awaitable[Client]],
        schedules_enabled: bool,
        *,
        pause_note: str = ADMIN_PAUSE_NOTE,
        resume_note: str = "resumed by the admin",
    ) -> None:
        self._connect = connect
        self._enabled = schedules_enabled
        self._pause_note = pause_note
        self._resume_note = resume_note
        self._client: Client | None = None
        self._lock = asyncio.Lock()

    async def _handles(self, handle: str) -> list[ScheduleHandle]:
        async with self._lock:
            if self._client is None:
                self._client = await self._connect()
        return [self._client.get_schedule_handle(i) for i in schedule_ids(handle)]

    async def pause(self, handle: str) -> None:
        await self._each(handle, lambda s: s.pause(note=self._pause_note))

    async def resume(self, handle: str, status: str) -> None:
        if status != "active" or not self._enabled:
            return
        await self._each(handle, lambda s: s.unpause(note=self._resume_note))

    async def _each(
        self, handle: str, change: Callable[[ScheduleHandle], Awaitable[None]]
    ) -> None:
        try:
            for schedule in await self._handles(handle):
                try:
                    await change(schedule)
                except RPCError as exc:
                    # Not created yet: schedule sync will create it as it should be.
                    if exc.status != RPCStatusCode.NOT_FOUND:
                        raise
        except (RPCError, RuntimeError) as exc:
            raise SignalFailed(f"couldn't change the schedules of {handle}") from exc
