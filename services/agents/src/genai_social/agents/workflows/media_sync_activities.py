"""Activities for MediaSyncWorkflow, bound to the worker-level PipelineDeps."""

from collections.abc import Awaitable, Callable
from typing import Any

from temporalio import activity

from genai_social.agents.reasoning.ports import MediaSyncResult, PipelineDeps


class MediaSyncActivities:
    def __init__(self, deps: PipelineDeps) -> None:
        self._deps = deps

    def all(self) -> list[Callable[..., Awaitable[Any]]]:
        return [self.sync]

    @activity.defn(name="media_sync")
    async def sync(self) -> MediaSyncResult:
        """Idempotent."""
        return await self._deps.public_media.sync()
