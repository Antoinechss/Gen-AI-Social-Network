"""Activities of the spawn workflows (docs/plans/spawn-wiring.md): they read and write
`platform.spawns` and run a spawn's phases. Bound to the worker's `SpawnRuntime`."""

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from temporalio import activity
from temporalio.exceptions import ApplicationError

from genai_social.spawn.importer import ImportNotBuilt
from genai_social.spawn.server import SpawnRuntime
from genai_social.spawn.sweep import Swept

logger = logging.getLogger(__name__)

NOT_BUILT = "ImportNotBuilt"
SWEEP_EVERY = timedelta(hours=1)


class SpawnClaim(BaseModel):
    """A phase to start."""

    spawn_id: str
    phase: str
    seq: int

    @property
    def workflow_id(self) -> str:
        return f"spawn-{self.spawn_id}-{self.phase}-{self.seq}"


class Reaped(BaseModel):
    expired: int = 0
    failed: int = 0
    files: int = 0
    folders: int = 0
    forms: int = 0


class SpawnActivities:
    def __init__(self, runtime: SpawnRuntime) -> None:
        self._runtime = runtime
        self._swept: datetime | None = None

    def all(self) -> list[Callable[..., Awaitable[Any]]]:
        return [self.dispatch, self.reap, self.run_phase]

    @activity.defn(name="spawn_dispatch")
    async def dispatch(self) -> list[SpawnClaim]:
        """The phases to start now. While the spawns switch is off nothing is claimed, and
        queued spawns say `paused`."""
        queue = self._runtime.queue
        if not await queue.enabled():
            await queue.show_paused(True)
            return []
        await queue.show_paused(False)
        claims = await queue.claim(
            self._runtime.clock(), max_running=self._runtime.settings.spawn_max_running
        )
        return [
            SpawnClaim(spawn_id=str(c.spawn_id), phase=c.phase, seq=c.seq)
            for c in claims
        ]

    @activity.defn(name="spawn_reap")
    async def reap(self) -> Reaped:
        """Spawns nobody picked in 72 hours expire; one stuck in `creating` or `spawning`
        fails and is refunded, so that its person is never blocked. The time the switch
        was off doesn't count against a spawn."""
        runtime, queue = self._runtime, self._runtime.queue
        now = runtime.clock()
        expired = await queue.expire(now)
        for spawn_id in expired:
            await runtime.ledger.release_hold(spawn_id)
        enabled, since = await queue.switched()
        failed = 0
        if enabled:
            for spawn_id, reason in await queue.stuck(now, since):
                if await queue.fail(spawn_id, reason, now):
                    await runtime.ledger.release_hold(spawn_id)
                    failed += 1
        swept = await self._sweep(now)
        return Reaped(
            expired=len(expired),
            failed=failed,
            files=swept.files,
            folders=swept.folders,
            forms=swept.forms,
        )

    async def _sweep(self, now: datetime) -> Swept:
        """What an erased account, or an ended spawn, left behind (spawn/sweep.py): once
        an hour, and a failure there never holds the reaping back."""
        if self._swept is not None and now - self._swept < SWEEP_EVERY:
            return Swept()
        self._swept = now
        try:
            return await self._runtime.sweeper().sweep(now)
        except Exception as exc:  # noqa: BLE001  (tried again in an hour)
            logger.error("spawn files not swept: %s", type(exc).__name__)
            return Swept()

    @activity.defn(name="spawn_run_phase")
    async def run_phase(self, spawn_id: str, phase: str, seq: int) -> str:
        try:
            return await self._runtime.phases().run(UUID(spawn_id), phase, seq)
        except ImportNotBuilt as exc:
            # Nothing to try again: the reaper refunds the spawn.
            raise ApplicationError(
                str(exc), type=NOT_BUILT, non_retryable=True
            ) from None
