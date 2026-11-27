"""Write side of the admin tool: the decision goes to the waiting PostWorkflow run
as its existing `review` signal. The workflow's hooks then publish or reject."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Protocol

from temporalio.client import Client
from temporalio.service import RPCError

from genai_social.agents.reasoning.ports import WorkflowRef
from genai_social.agents.workflows.models import ReviewDecision
from genai_social.agents.workflows.post_workflow import PostWorkflow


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
