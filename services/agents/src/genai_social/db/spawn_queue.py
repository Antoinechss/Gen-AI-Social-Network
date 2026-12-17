"""What the agents' workers do to `platform.spawns` (docs/plans/spawn-wiring.md, PR 4).

Postgres is the state machine. The API queues a phase (`queued_phase`, a new `phase_seq`);
the dispatcher claims it and starts a workflow, whose id is made of the spawn, the phase
and the sequence number; the phase ends by changing the row in one statement. Every
change here is guarded by the state it expects, so that the API's changes (a pick, a try
again) and a worker's never undo each other, and every statement keeps the CHECKs that tie
a status to its reason or expiry.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import IntegrityError

from genai_social.db.agent_tables import PersonaRow
from genai_social.db.api_tables import UserRow
from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import ReservedHandleRow
from genai_social.db.spawn_tables import (
    SpawnRow,
    SpawnTicketEventRow,
    SwitchRow,
)

SPAWNS_SWITCH = "spawns"
EXPIRES_AFTER = timedelta(hours=72)
CREATING_TIMEOUT = timedelta(minutes=15)
SPAWNING_TIMEOUT = timedelta(minutes=30)
BUSY_AFTER = timedelta(minutes=30)
"""How long a finish phase waits for room in the pool before the spawn is `busy`."""
LEASE = timedelta(minutes=3)
"""A claim is fresh for this long: a phase that is still running is claimed again (the
workflow id is the same, so nothing starts twice) and one that was never started is
claimed by the next tick."""
MAX_RUNNING = 3
"""Spawns whose phase runs at the same time, overall."""


@dataclass(frozen=True)
class Claim:
    spawn_id: UUID
    phase: str
    seq: int

    @property
    def workflow_id(self) -> str:
        return f"spawn-{self.spawn_id}-{self.phase}-{self.seq}"


@dataclass(frozen=True)
class SpawnView:
    """What a phase needs to know about its spawn's row."""

    id: UUID
    user_id: UUID
    status: str
    form: dict[str, object] | None
    judged_at: datetime
    verdict: str
    show_credit: bool
    tries_used: int
    tries_max: int
    chosen_look_id: UUID | None
    chosen_voice_id: UUID | None
    persona_id: UUID | None
    queued_phase: str | None
    phase_seq: int
    extra_cap_usd: float
    hold_waiting_since: datetime | None
    intro_status: str | None
    voice_tries_left: int


class SpawnQueue:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    # --- The switch ---

    async def enabled(self) -> bool:
        """Off if the row is missing: nothing is made without it."""
        async with self._sessions() as session:
            return bool(
                await session.scalar(
                    select(SwitchRow.enabled).where(SwitchRow.name == SPAWNS_SWITCH)
                )
            )

    async def switched(self) -> tuple[bool, datetime | None]:
        async with self._sessions() as session:
            row = await session.get(SwitchRow, SPAWNS_SWITCH)
        return (False, None) if row is None else (row.enabled, row.changed_at)

    async def set_switch(self, enabled: bool, *, reason: str, by: str) -> None:
        if not reason.strip() or not by.strip():
            raise ValueError("a switch needs a reason and a name")
        async with self._sessions.begin() as session:
            row = await session.get(SwitchRow, SPAWNS_SWITCH, with_for_update=True)
            if row is None:
                session.add(
                    SwitchRow(
                        name=SPAWNS_SWITCH,
                        enabled=enabled,
                        reason=reason.strip(),
                        changed_by=by.strip(),
                    )
                )
            elif row.enabled != enabled:
                row.enabled, row.reason, row.changed_by = (
                    enabled,
                    reason.strip(),
                    by.strip(),
                )
                row.changed_at = func.now()  # type: ignore[assignment]

    # --- The dispatcher ---

    async def claim(
        self,
        now: datetime,
        *,
        max_running: int = MAX_RUNNING,
        lease: timedelta = LEASE,
    ) -> list[Claim]:
        """The phases to start now. A phase is claimed when it was never, or its claim is
        stale; `max_running` spawns at the same time, overall (the others wait, still
        `creating`). Two dispatchers never claim the same row (`SKIP LOCKED`)."""
        fresh = SpawnRow.claimed_at > now - lease
        async with self._sessions.begin() as session:
            running = int(
                await session.scalar(
                    select(func.count()).where(
                        SpawnRow.queued_phase.is_not(None), fresh
                    )
                )
                or 0
            )
            room = max_running - running
            if room <= 0:
                return []
            rows = (
                await session.execute(
                    select(SpawnRow.id, SpawnRow.queued_phase, SpawnRow.phase_seq)
                    .where(
                        SpawnRow.queued_phase.is_not(None),
                        or_(SpawnRow.claimed_at.is_(None), ~fresh),
                    )
                    .order_by(SpawnRow.updated_at)
                    .limit(room)
                    .with_for_update(skip_locked=True)
                )
            ).all()
            if not rows:
                return []
            await session.execute(
                update(SpawnRow)
                .where(SpawnRow.id.in_([row.id for row in rows]))
                .values(claimed_at=now)
            )
        return [Claim(row.id, str(row.queued_phase), row.phase_seq) for row in rows]

    async def show_paused(self, paused: bool) -> None:
        """While the switch is off, queued spawns say `paused`; they say `queued` again
        when it is on."""
        before, after = ("queued", "paused") if paused else ("paused", "queued")
        async with self._sessions.begin() as session:
            await session.execute(
                update(SpawnRow)
                .where(SpawnRow.step == before, SpawnRow.queued_phase.is_not(None))
                .values(step=after)
            )

    # --- Handles ---

    async def taken_handles(self) -> frozenset[str]:
        """Every handle a new genial must not take: the agents', the people's usernames
        (a genial never takes a person's name), the handles of purged genials (ADR 0047)
        and the ones other spawns reserved."""
        async with self._sessions() as session:
            found = [
                *await session.scalars(select(PersonaRow.handle)),
                *await session.scalars(select(UserRow.username)),
                *await session.scalars(select(ReservedHandleRow.handle)),
                *await session.scalars(
                    select(SpawnRow.handle).where(SpawnRow.handle.is_not(None))
                ),
            ]
        return frozenset(str(handle) for handle in found)

    async def reserve_handle(self, spawn_id: UUID, handle: str) -> bool:
        """Keep a handle for this spawn (unique over all spawns). False if another spawn
        has it: the caller takes the next one."""
        try:
            async with self._sessions.begin() as session:
                await session.execute(
                    update(SpawnRow)
                    .where(SpawnRow.id == spawn_id)
                    .values(handle=handle)
                )
        except IntegrityError:
            return False
        return True

    # --- A phase ---

    async def view(self, spawn_id: UUID) -> SpawnView | None:
        async with self._sessions() as session:
            row = await session.get(SpawnRow, spawn_id)
        if row is None:
            return None
        return SpawnView(
            id=row.id,
            user_id=row.user_id,
            status=row.status,
            form=row.form,
            judged_at=row.judged_at,
            verdict=row.verdict,
            show_credit=row.show_credit,
            tries_used=row.tries_used,
            tries_max=row.tries_max,
            chosen_look_id=row.chosen_look_id,
            chosen_voice_id=row.chosen_voice_id,
            voice_tries_left=row.voice_tries_left,
            persona_id=row.persona_id,
            queued_phase=row.queued_phase,
            phase_seq=row.phase_seq,
            extra_cap_usd=float(row.extra_cap_usd),
            hold_waiting_since=row.hold_waiting_since,
            intro_status=row.intro_status,
        )

    async def step(self, spawn_id: UUID, step: str | None, now: datetime) -> None:
        """What is being made now, for the app. Only while a phase is queued or running
        (a spawn that ended keeps no step)."""
        async with self._sessions.begin() as session:
            await session.execute(
                update(SpawnRow)
                .where(
                    SpawnRow.id == spawn_id,
                    SpawnRow.status.in_(("creating", "spawning")),
                )
                .values(step=step, updated_at=now)
            )

    async def looks_ready(self, spawn_id: UUID, seq: int, now: datetime) -> bool:
        """The set is made: the spawner can pick. One statement (a CHECK ties the expiry to
        the status). False if the API queued something else meanwhile."""
        async with self._sessions.begin() as session:
            done = await session.execute(
                update(SpawnRow)
                .where(
                    SpawnRow.id == spawn_id,
                    SpawnRow.phase_seq == seq,
                    SpawnRow.status == "creating",
                    SpawnRow.tries_used < SpawnRow.tries_max,
                )
                .values(
                    status="looks_ready",
                    step=None,
                    expires_at=now + EXPIRES_AFTER,
                    tries_used=SpawnRow.tries_used + 1,
                    queued_phase=None,
                    claimed_at=None,
                    updated_at=now,
                )
            )
        return bool(done.rowcount)  # type: ignore[attr-defined]

    async def voices_ready(self, spawn_id: UUID, seq: int, now: datetime) -> bool:
        """The new voices are made (or could not be, and the old ones stay): back to the pick,
        with a new 72 hours. The looks' tries are not used. False if the API queued something
        else meanwhile."""
        async with self._sessions.begin() as session:
            done = await session.execute(
                update(SpawnRow)
                .where(
                    SpawnRow.id == spawn_id,
                    SpawnRow.phase_seq == seq,
                    SpawnRow.status == "creating",
                )
                .values(
                    status="looks_ready",
                    step=None,
                    expires_at=now + EXPIRES_AFTER,
                    queued_phase=None,
                    claimed_at=None,
                    updated_at=now,
                )
            )
        return bool(done.rowcount)  # type: ignore[attr-defined]

    async def request_voices(self, spawn_id: UUID, now: datetime) -> str:
        """What `POST /spawn/genials/{id}/voices` does, for the owner's own command
        (`spawn.redo_voices`): `queued`, or why not (`not_ready`, `expired`, `no_tries_left`).
        One statement; the API's `request_voices` is the same change."""
        async with self._sessions.begin() as session:
            row = await session.get(SpawnRow, spawn_id, with_for_update=True)
            if (
                row is None
                or row.status != "looks_ready"
                # A clip is made from the picked look: there must be one.
                or (row.voice_kind == "clip" and row.chosen_look_id is None)
            ):
                return "not_ready"
            if row.expires_at is not None and row.expires_at <= now:
                return "expired"
            if row.voice_tries_left <= 0:
                return "no_tries_left"
            await session.execute(
                update(SpawnRow)
                .where(SpawnRow.id == spawn_id)
                .values(
                    status="creating",
                    step="queued",
                    expires_at=None,
                    queued_phase="voices",
                    phase_seq=SpawnRow.phase_seq + 1,
                    claimed_at=None,
                    updated_at=now,
                    voice_tries_left=row.voice_tries_left - 1,
                )
            )
        return "queued"

    async def spawned(
        self, spawn_id: UUID, seq: int, persona_id: UUID, now: datetime
    ) -> bool:
        async with self._sessions.begin() as session:
            done = await session.execute(
                update(SpawnRow)
                .where(
                    SpawnRow.id == spawn_id,
                    SpawnRow.phase_seq == seq,
                    SpawnRow.status == "spawning",
                )
                .values(
                    status="spawned",
                    step=None,
                    persona_id=persona_id,
                    # The intro video is next: made now, then shown to the owner.
                    queued_phase="intro",
                    phase_seq=SpawnRow.phase_seq + 1,
                    claimed_at=None,
                    intro_status="making",
                    hold_waiting_since=None,
                    updated_at=now,
                )
            )
        return bool(done.rowcount)  # type: ignore[attr-defined]

    async def intro_made(self, spawn_id: UUID, seq: int, now: datetime) -> bool:
        """The intro video is made and goes to the owner for review."""
        async with self._sessions.begin() as session:
            done = await session.execute(
                update(SpawnRow)
                .where(
                    SpawnRow.id == spawn_id,
                    SpawnRow.phase_seq == seq,
                    SpawnRow.status == "spawned",
                )
                .values(
                    intro_status="in_review",
                    queued_phase=None,
                    claimed_at=None,
                    updated_at=now,
                )
            )
        return bool(done.rowcount)  # type: ignore[attr-defined]

    async def intro_failed(self, spawn_id: UUID, seq: int, now: datetime) -> None:
        """The intro could not be made (the provider failed, or the job may have been sent):
        nothing is queued, so nothing is paid again; `pending` says it has none. The
        genial stays, hidden, and the ticket stays consumed (the admin decides)."""
        async with self._sessions.begin() as session:
            await session.execute(
                update(SpawnRow)
                .where(SpawnRow.id == spawn_id, SpawnRow.phase_seq == seq)
                .values(
                    intro_status="pending",
                    queued_phase=None,
                    claimed_at=None,
                    updated_at=now,
                )
            )

    async def retry_intro(self, spawn_id: UUID, now: datetime) -> str:
        """Queue the intro phase again for a genial whose intro could not be made (`pending`:
        see `intro_failed`): `queued`, or `not_failed` for anything else. Nothing is paid
        again for what was made: the video job is saved, and the phase continues from it."""
        async with self._sessions.begin() as session:
            done = await session.execute(
                update(SpawnRow)
                .where(
                    SpawnRow.id == spawn_id,
                    SpawnRow.status == "spawned",
                    SpawnRow.intro_status == "pending",
                    SpawnRow.queued_phase.is_(None),
                )
                .values(
                    intro_status="making",
                    queued_phase="intro",
                    phase_seq=SpawnRow.phase_seq + 1,
                    claimed_at=None,
                    updated_at=now,
                )
            )
        return "queued" if done.rowcount else "not_failed"  # type: ignore[attr-defined]

    async def intro_approved(self, spawn_id: UUID, now: datetime) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                update(SpawnRow)
                .where(SpawnRow.id == spawn_id)
                .values(intro_status="approved", updated_at=now)
            )

    async def intro_rejected(
        self, spawn_id: UUID, now: datetime, remake_usd: float
    ) -> str:
        """The owner rejected the intro. The first time it is made again for free (one
        more video, with `remake_usd` more allowance on the spawn's cap): `remake`. The
        second time the genial is archived by the caller and the ticket refunded:
        `final`. Returns what happened, or `stale` for a spawn not waiting for a review."""
        async with self._sessions.begin() as session:
            row = await session.get(SpawnRow, spawn_id, with_for_update=True)
            if row is None or row.intro_status != "in_review":
                return "stale"
            if row.intro_remakes_left > 0:
                row.intro_remakes_left -= 1
                row.intro_status = "remake"
                row.extra_cap_usd = row.extra_cap_usd + Decimal(str(remake_usd))
                row.queued_phase = "intro"
                row.phase_seq += 1
                row.claimed_at = None
                row.updated_at = now
                return "remake"
            row.intro_status = "rejected"
            row.ticket = "refunded"
            row.updated_at = now
            session.add(
                SpawnTicketEventRow(
                    id=uuid4(),
                    spawn_id=spawn_id,
                    state="refunded",
                    reason="The intro was rejected twice.",
                )
            )
            return "final"

    async def requeue(
        self,
        spawn_id: UUID,
        seq: int,
        step: str,
        now: datetime,
        *,
        waiting: bool = False,
    ) -> None:
        """A phase that could not go on (the switch is off, no room in the pool): it stays
        queued, and the dispatcher takes it again."""
        values: dict[str, object] = {
            "step": step,
            "claimed_at": None,
            "updated_at": now,
        }
        if waiting:
            values["hold_waiting_since"] = func.coalesce(
                SpawnRow.hold_waiting_since, now
            )
        async with self._sessions.begin() as session:
            await session.execute(
                update(SpawnRow)
                .where(SpawnRow.id == spawn_id, SpawnRow.phase_seq == seq)
                .values(**values)
            )

    async def fail(self, spawn_id: UUID, reason: str, now: datetime) -> bool:
        """The spawn could not be made: `failed`, its ticket refunded. Only a spawn that
        is still being made fails; a genial that exists never does."""
        async with self._sessions.begin() as session:
            done = await session.execute(
                update(SpawnRow)
                .where(
                    SpawnRow.id == spawn_id,
                    SpawnRow.status.in_(("creating", "spawning", "looks_ready")),
                )
                .values(
                    status="failed",
                    failure_reason=reason,
                    step=None,
                    expires_at=None,
                    queued_phase=None,
                    claimed_at=None,
                    hold_waiting_since=None,
                    ticket="refunded",
                    updated_at=now,
                )
            )
            if not done.rowcount:  # type: ignore[attr-defined]
                return False
            session.add(
                SpawnTicketEventRow(
                    id=uuid4(),
                    spawn_id=spawn_id,
                    state="refunded",
                    reason=f"The spawn failed: {reason}.",
                )
            )
        return True

    # --- The reaper ---

    async def expire(self, now: datetime) -> list[UUID]:
        """Looks nobody picked for 72 hours: `expired`, the hold on the ticket released."""
        async with self._sessions.begin() as session:
            ids = list(
                await session.scalars(
                    update(SpawnRow)
                    .where(SpawnRow.status == "looks_ready", SpawnRow.expires_at <= now)
                    .values(
                        status="expired",
                        step=None,
                        expires_at=None,
                        queued_phase=None,
                        claimed_at=None,
                        ticket="released",
                        updated_at=now,
                    )
                    .returning(SpawnRow.id)
                )
            )
            for spawn_id in ids:
                session.add(
                    SpawnTicketEventRow(
                        id=uuid4(),
                        spawn_id=spawn_id,
                        state="released",
                        reason="Nothing was picked in 72 hours.",
                    )
                )
        return ids

    async def stuck(
        self, now: datetime, since: datetime | None
    ) -> list[tuple[UUID, str]]:
        """Spawns to fail, and why. `since`: when the switch was last turned on (the time
        it was off doesn't count against a spawn). A finish that waited for room in the
        pool for 30 minutes is `busy`; anything else that stayed in `creating` for 15
        minutes or in `spawning` for 30 is `timed_out`."""
        floor = since or datetime.min.replace(tzinfo=now.tzinfo)
        updated = func.greatest(SpawnRow.updated_at, floor)
        async with self._sessions() as session:
            rows = (
                await session.execute(
                    select(SpawnRow.id, SpawnRow.hold_waiting_since).where(
                        or_(
                            and_(
                                SpawnRow.status == "creating",
                                updated < now - CREATING_TIMEOUT,
                            ),
                            and_(
                                SpawnRow.status == "spawning",
                                updated < now - SPAWNING_TIMEOUT,
                            ),
                            and_(
                                SpawnRow.status == "spawning",
                                SpawnRow.hold_waiting_since < now - BUSY_AFTER,
                            ),
                        )
                    )
                )
            ).all()
        return [
            (
                row.id,
                "busy"
                if row.hold_waiting_since and row.hold_waiting_since < now - BUSY_AFTER
                else "timed_out",
            )
            for row in rows
        ]
