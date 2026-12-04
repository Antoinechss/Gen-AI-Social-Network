"""Activities for MediaSyncWorkflow, bound to the worker-level PipelineDeps."""

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from temporalio import activity

from genai_social.agents.reasoning.ports import MediaSyncResult, PipelineDeps

logger = logging.getLogger(__name__)


class MediaSyncActivities:
    def __init__(self, deps: PipelineDeps) -> None:
        self._deps = deps

    def all(self) -> list[Callable[..., Awaitable[Any]]]:
        return [self.sync]

    @activity.defn(name="media_sync")
    async def sync(self) -> MediaSyncResult:
        """Idempotent. Also purges the text of comments removed more than 30 days ago
        (#158): this job always runs. A failure there never holds the media back."""
        try:
            if purged := await self._deps.platform.purge_removed_comments(
                datetime.now(UTC)
            ):
                logger.info("purged %d removed comment(s)", purged)
        except Exception as exc:  # noqa: BLE001  (tried again at the next sync)
            logger.error("removed comments not purged: %s", type(exc).__name__)
        return await self._deps.public_media.sync()
