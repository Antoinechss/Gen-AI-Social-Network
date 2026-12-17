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

from genai_social.agents.reasoning.ports import PipelineDeps, ReviewContext, WorkflowRef
from genai_social.agents.workflows.models import ReviewInput
from genai_social.alerts.build import build_sweep
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.personas.archive import set_archived
from genai_social.spawn.importer import ImportNotBuilt
from genai_social.spawn.intro_post import request_of, spec_of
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
    def __init__(self, runtime: SpawnRuntime, deps: PipelineDeps | None = None) -> None:
        """`deps`: the worker's, for the intro's review (the post, its approval hooks, the
        public bucket)."""
        self._runtime = runtime
        self._deps = deps
        self._swept: datetime | None = None
        self._alerts = build_sweep(runtime.sessions, runtime.settings)

    def all(self) -> list[Callable[..., Awaitable[Any]]]:
        return [
            self.dispatch,
            self.reap,
            self.run_phase,
            self.submit_intro,
            self.intro_approved,
            self.intro_rejected,
        ]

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
        await self._alert(now)
        return Reaped(
            expired=len(expired),
            failed=failed,
            files=swept.files,
            folders=swept.folders,
            forms=swept.forms,
        )

    async def _alert(self, now: datetime) -> None:
        """Tell the owner what failed or is stuck (alerts/sweep.py): at most once a minute, and a
        failure here never holds the reaping back."""
        if self._alerts is None:
            return
        try:
            await self._alerts.run(now)
        except Exception as exc:  # noqa: BLE001  (tried again in a minute)
            logger.error("alerts not swept: %s", type(exc).__name__)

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

    # --- The owner's review of the intro ---

    @activity.defn(name="spawn_submit_intro")
    async def submit_intro(self, spawn_id: str) -> ReviewInput:
        """Put the intro video among the posts waiting for review, under this workflow run,
        so that the owner's decision in the admin's queue comes back here."""
        deps = self._need_deps()
        view = await self._runtime.queue.view(UUID(spawn_id))
        if view is None or view.persona_id is None:
            raise ApplicationError("no genial to review", non_retryable=True)
        spawner = self._runtime.spawner_factory or self._runtime.build_spawner
        run = await spawner(UUID(spawn_id)).store.load(spawn_id)
        if run.intro is None:
            raise ApplicationError("the intro isn't made", non_retryable=True)
        persona = await deps.personas.get(view.persona_id)
        request = request_of(persona, run.intro)
        info = activity.info()
        if not info.workflow_id or not info.workflow_run_id:
            raise ApplicationError("not run by a workflow", non_retryable=True)
        await deps.platform.submit_for_review(
            request,
            ReviewContext(
                workflow=WorkflowRef(info.workflow_id, info.workflow_run_id),
                spec=spec_of(persona, run.intro),
                intro=True,
            ),
        )
        return ReviewInput(persona=persona, request=request)

    @activity.defn(name="spawn_intro_approved")
    async def intro_approved(self, spawn_id: str) -> bool:
        """The owner approved: the genial is public, the intro is its first post."""
        deps, runtime = self._need_deps(), self._runtime
        view = await runtime.queue.view(UUID(spawn_id))
        if view is None or view.persona_id is None:
            return False
        done = await runtime.importer.publish_genial(view.persona_id, deps.public_media)
        await self._start_life(view.id, view.persona_id)
        await runtime.queue.intro_approved(view.id, runtime.clock())
        await runtime.ledger.release_hold(view.id)
        return done

    async def _start_life(self, spawn_id: UUID, persona_id: UUID) -> None:
        """The ticket's weeks start now (the owner's decision of 2026-12-12), and the genial
        gets its daily-life schedules. Its posts have no schedule: they follow its
        entitlements. Safe to repeat."""
        # Here, not at the top: schedules.py imports the spawn workflows.
        from genai_social.agents.workflows.schedules import sync_persona_schedules

        deps, runtime = self._need_deps(), self._runtime
        if deps.entitlements is not None:
            await deps.entitlements.grant_ticket(persona_id, spawn_id, runtime.clock())
        persona = await deps.personas.get(persona_id)
        await sync_persona_schedules(
            activity.client(),
            persona,
            enabled=runtime.settings.schedules_enabled,
            entitled=True,
        )

    @activity.defn(name="spawn_intro_rejected")
    async def intro_rejected(self, spawn_id: str) -> str:
        """The first rejection means one free remake; the second archives the genial and
        refunds the ticket. Returns `remake`, `final` or `stale`."""
        runtime = self._runtime
        view = await runtime.queue.view(UUID(spawn_id))
        if view is None or view.persona_id is None:
            return "stale"
        outcome = await runtime.queue.intro_rejected(
            view.id, runtime.clock(), float(runtime.settings.spawn_remake_usd)
        )
        if outcome == "final":
            persona = await PostgresPersonaRepository(runtime.sessions).get(
                view.persona_id
            )
            await set_archived(
                runtime.sessions,
                [persona.core.handle],
                "The intro was rejected twice.",
                "spawn",
            )
            await runtime.ledger.release_hold(view.id)
        return outcome

    def _need_deps(self) -> PipelineDeps:
        if self._deps is None:
            raise ApplicationError(
                "the worker has no pipeline deps", non_retryable=True
            )
        return self._deps

    @activity.defn(name="spawn_run_phase")
    async def run_phase(self, spawn_id: str, phase: str, seq: int) -> str:
        try:
            return await self._runtime.phases().run(UUID(spawn_id), phase, seq)
        except ImportNotBuilt as exc:
            # Nothing to try again: the reaper refunds the spawn.
            raise ApplicationError(
                str(exc), type=NOT_BUILT, non_retryable=True
            ) from None
