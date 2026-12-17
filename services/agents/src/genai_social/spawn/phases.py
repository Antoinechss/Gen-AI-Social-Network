"""The phases of a spawn, as the agents' workers run them (docs/plans/spawn-wiring.md).

A phase is one short piece of work that starts from the spawn's row and ends by changing it
in one statement:

- `looks`: the persona file, three looks (checked) and three voice samples, made at the same
  time; then `looks_ready`. A "try again" makes only new looks. A `clip` spawn makes no voice
  here (ADR 0051): the person picks a look first.
- `voices`: new voices, or a `clip` spawn's next clip of the picked look.
- `finish`: keeps room in the spawn pool for what is left, makes the other angles, and
  imports the genial; then `spawned`.

The work is saved after each paid call, every paid call has a stable job key, and a phase
that is run again continues what it saved: running one twice never pays twice. A phase never
judges the form (the API did, and recorded `publish`) and never changes a spawn that is not
the one it was started for (the sequence number of the phase must still be the row's).
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal, Protocol
from uuid import UUID

from pydantic import ValidationError

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import BudgetExceeded, TransientError
from genai_social.db.spawn_queue import SpawnQueue, SpawnView
from genai_social.llm.budget import BudgetLimits
from genai_social.spawn.calls import SpawnsPaused
from genai_social.spawn.form import FormProblem, form_from_stored
from genai_social.spawn.importer import Importer
from genai_social.spawn.pipeline import LooksFailed, Spawner, StepError
from genai_social.spawn.run import NoSuchRun, SpawnRun

logger = logging.getLogger(__name__)

Outcome = Literal["done", "waiting", "paused", "failed", "stale"]
PHASES = ("looks", "finish", "intro", "voices")


class HoldLedger(Protocol):
    """What the phases ask of the cost ledger (db/costs.py)."""

    async def hold(
        self,
        spawn_id: UUID,
        amount_usd: Decimal,
        ts: datetime,
        limits: BudgetLimits,
        *,
        topup: bool = False,
    ) -> bool: ...

    async def release_hold(self, spawn_id: UUID) -> None: ...


@dataclass
class SpawnPhases:
    queue: SpawnQueue
    ledger: HoldLedger
    spawner_for: Callable[[UUID], Spawner]
    importer: Importer
    limits: BudgetLimits
    hold_usd: Decimal
    """What the finish phase keeps in the pool: the worst case of what is left to make."""
    remake_usd: Decimal = Decimal("2.5")
    """What a remake of the intro adds to the spawn's cap, and keeps in the pool."""
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)

    async def run(self, spawn_id: UUID, phase: str, seq: int) -> Outcome:
        """Raises TransientError for what is worth another try (Temporal retries it), and
        anything unexpected; everything else ends in the spawn's row."""
        view = await self.queue.view(spawn_id)
        if view is None or view.phase_seq != seq or view.queued_phase != phase:
            return "stale"  # the API queued something else, or the spawn is gone
        if view.verdict != "publish" or view.form is None:
            return await self._fail(spawn_id, "provider_error")  # never judged: refuse
        if not await self.queue.enabled():
            await self.queue.requeue(spawn_id, seq, "paused", self.clock())
            return "paused"
        try:
            if phase == "looks":
                return await self._looks(view, seq)
            if phase == "finish":
                return await self._finish(view, seq)
            if phase == "intro":
                return await self._intro(view, seq)
            if phase == "voices":
                return await self._voices(view, seq)
            raise ValueError(f"no such phase: {phase!r}")
        except SpawnsPaused:
            await self.queue.requeue(spawn_id, seq, "paused", self.clock())
            return "paused"
        except BudgetExceeded as exc:  # no room in the pool now: wait, then `busy`
            logger.warning("spawn %s waits for the pool: %s", spawn_id, exc)
            await self.queue.requeue(
                spawn_id, seq, "queued", self.clock(), waiting=True
            )
            return "waiting"
        except LooksFailed:
            return await self._fail(spawn_id, "looks_failed", phase, seq)
        except (StepFailed, StepError, FormProblem, ValidationError) as exc:
            # The provider failed for good, or the job may already have been sent: it is
            # not sent again, and the person is refunded (what was paid is in the ledger).
            logger.error("spawn %s failed: %s", spawn_id, type(exc).__name__)
            return await self._fail(spawn_id, "provider_error", phase, seq)
        except TransientError:
            raise

    # --- looks ---

    async def _looks(self, view: SpawnView, seq: int) -> Outcome:
        if view.status != "creating":
            return "stale"
        spawner = self._spawner(view)
        form = form_from_stored(view.form or {})
        now = self.clock()
        try:
            run = await spawner.store.load(str(view.id))
        except NoSuchRun:
            await self.queue.step(view.id, "writing_profile", now)
            run = await spawner.begin(
                str(view.id),
                form,
                view.judged_at,
                taken=await self.queue.taken_handles(),
                reserve=lambda handle: self.queue.reserve_handle(view.id, handle),
            )
        await self.queue.step(view.id, "drawing_looks", self.clock())
        wanted = len(spawner.config.looks)
        again = (
            view.tries_used >= 1 and len(run.looks) >= wanted and run.picked is None
        )  # a "try again": a whole new set
        if run.voice_options or run.voice_kind == "clip":  # a clip needs the pick
            await spawner.looks(run, redo=again)
        else:
            made = await asyncio.gather(
                spawner.looks(run, redo=again),
                spawner.voices(run),
                return_exceptions=True,
            )
            for result in made:  # both were saved before anything is raised
                if isinstance(result, BaseException):
                    raise result
        if not await self.queue.looks_ready(view.id, seq, self.clock()):
            return "stale"
        return "done"

    # --- voices ---

    async def _voices(self, view: SpawnView, seq: int) -> Outcome:
        """New voices (the spawner asked): one more call of the voice model, for the same
        line, on the spawn's own cap. The looks are untouched. If the voices could not be
        made, the spawn goes back to the pick with the voices it had (the try is spent): the
        looks it made are not lost for a failed voice call."""
        if view.status != "creating":
            return "stale"
        spawner = self._spawner(view)
        try:
            run = await spawner.store.load(str(view.id))
        except NoSuchRun:
            return await self._fail(view.id, "provider_error", "voices", seq)
        await self.queue.step(view.id, "making_voices", self.clock())
        try:
            if run.voice_kind == "clip":
                if view.chosen_look_id is None:
                    return "stale"
                await spawner.pick_if_needed(run, view.chosen_look_id)
            await spawner.voices(run, again=True, attempt=seq)
        except (StepFailed, StepError) as exc:
            logger.error(
                "spawn %s: no new voices (%s): it keeps the ones it had",
                view.id,
                type(exc).__name__,
            )
        if run.voice_kind == "clip" and (
            not run.voice_options  # the first clip failed: there is nothing to offer
            or (
                view.voice_tries_left <= 0
                and not any(option.keepable for option in run.voice_options)
            )
        ):  # nothing can be kept and nothing more can be asked for: refunded (ADR 0051)
            return await self._fail(view.id, "provider_error", "voices", seq)
        if not await self.queue.voices_ready(view.id, seq, self.clock()):
            return "stale"
        return "done"

    # --- finish ---

    async def _finish(self, view: SpawnView, seq: int) -> Outcome:
        look_id, voice_id = view.chosen_look_id, view.chosen_voice_id
        if view.status != "spawning" or look_id is None or voice_id is None:
            return "stale"
        if not await self.ledger.hold(
            view.id, self.hold_usd, self.clock(), self._limits_for(view)
        ):
            await self.queue.requeue(view.id, seq, "queued", self.clock(), waiting=True)
            return "waiting"
        spawner = self._spawner(view)
        run = await spawner.store.load(str(view.id))
        await self.queue.step(view.id, "drawing_angles", self.clock())
        self._pick(run, look_id, voice_id)
        await spawner.pick_if_needed(run, look_id)
        if run.voice_kind == "clip":  # the voice is made before anything else is paid
            await spawner.pick_voice_if_needed(run, voice_id)
            await spawner.ensure_voice(run)
        await spawner.angles(run)
        await spawner.pick_voice_if_needed(run, voice_id)
        await self.queue.step(view.id, "setting_up", self.clock())
        persona_id = await self.importer.import_genial(view, run)
        if not await self.queue.spawned(view.id, seq, persona_id, self.clock()):
            return "stale"
        return "done"

    # --- intro ---

    async def _intro(self, view: SpawnView, seq: int) -> Outcome:
        """The genial's first video, from its plan: the paid part that comes last. Made
        after the genial exists, within the spawn's cap and the room kept for it; a remake
        (the owner rejected the first) has its own allowance. Then it goes to the owner."""
        if view.status != "spawned" or view.persona_id is None:
            return "stale"
        remake = view.intro_status == "remake"
        if remake and not await self.ledger.hold(
            view.id,
            self.remake_usd,
            self.clock(),
            self._limits_for(view),
            topup=True,
        ):
            await self.queue.requeue(view.id, seq, "queued", self.clock(), waiting=True)
            return "waiting"
        spawner = self._spawner(view)
        run = await spawner.store.load(str(view.id))
        if remake and run.intro is not None:
            await spawner.remake_intro(run)
        if run.intro is None:
            await spawner.intro(run)
        if not await self.queue.intro_made(view.id, seq, self.clock()):
            return "stale"
        return "done"

    def _limits_for(self, view: SpawnView) -> BudgetLimits:
        return replace(
            self.limits,
            spawn_cap_usd=self.limits.spawn_cap_usd + Decimal(str(view.extra_cap_usd)),
        )

    def _spawner(self, view: SpawnView) -> Spawner:
        """A spawner for this spawn, whose calls may cost up to its cap (a remake's allowance
        raises it)."""
        spawner = self.spawner_for(view.id)
        cap = self.limits.spawn_cap_usd + Decimal(str(view.extra_cap_usd))
        if hasattr(spawner.costs, "cap_usd"):
            spawner.costs.cap_usd = cap  # type: ignore[attr-defined]
        return spawner

    @staticmethod
    def _pick(run: SpawnRun, look_id: UUID, voice_id: UUID) -> None:
        """Both ids must be this run's current candidates: anything else never reaches a
        paid call."""
        if not any(look.id == look_id for look in run.looks):
            raise StepError("the picked look is not one of this run's looks")
        if not any(option.id == voice_id for option in run.voice_options):
            raise StepError("the picked voice is not one of this run's samples")

    async def _fail(
        self, spawn_id: UUID, reason: str, phase: str = "", seq: int = 0
    ) -> Outcome:
        """The spawn ends as `failed` and is refunded. The intro is different: the genial
        exists, so it stays, with no intro and nothing queued (the video is never sent
        again by itself); the admin sees it on the Spawns page."""
        if phase == "intro":
            await self.queue.intro_failed(spawn_id, seq, self.clock())
            return "failed"
        if await self.queue.fail(spawn_id, reason, self.clock()):
            await self.ledger.release_hold(spawn_id)
        return "failed"
