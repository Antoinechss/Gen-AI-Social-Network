"""The Spawns page: the kill switch for making genials, and what is being made
(docs/plans/spawn-wiring.md). Reads only, except the switch, which is a row in
`platform.switches` (the API and the workers read it): turning it on lets the API accept a
spawn and the dispatcher start work that costs money, so it needs a reason and is kept
with who changed it and when."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy import func, select

from genai_social.admin.moderation import ReasonRequired
from genai_social.db.engine import Sessions
from genai_social.db.spawn_queue import SpawnQueue
from genai_social.db.spawn_tables import SpawnRow, SwitchRow

MAX_REASON = 200
RECENT = 20


@dataclass(frozen=True)
class SwitchState:
    enabled: bool
    reason: str
    changed_by: str
    changed_at: datetime | None


@dataclass(frozen=True)
class SpawnLine:
    id: UUID
    name: str
    status: str
    step: str | None
    phase: str | None
    tries: str
    ticket: str
    failure: str | None
    created_at: datetime
    updated_at: datetime
    genial: str | None = None
    """The handle of the genial it made (its page), once it is `spawned`."""
    intro: str | None = None


@dataclass(frozen=True)
class SpawnsOverview:
    switch: SwitchState
    by_status: dict[str, int]
    recent: list[SpawnLine]
    intros_waiting: int = 0
    """Intro videos waiting for the owner's review (in the review queue)."""


class SpawnAdmin(Protocol):
    async def overview(self) -> SpawnsOverview: ...

    async def set_switch(self, enabled: bool, reason: str, by: str) -> None: ...


class PostgresSpawnAdmin:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions
        self._queue = SpawnQueue(sessions)

    async def overview(self) -> SpawnsOverview:
        async with self._sessions() as session:
            switch = await session.get(SwitchRow, "spawns")
            counts = (
                await session.execute(
                    select(SpawnRow.status, func.count()).group_by(SpawnRow.status)
                )
            ).all()
            waiting = await session.scalar(
                select(func.count()).where(SpawnRow.intro_status == "in_review")
            )
            rows = (
                await session.scalars(
                    select(SpawnRow).order_by(SpawnRow.created_at.desc()).limit(RECENT)
                )
            ).all()
        return SpawnsOverview(
            switch=SwitchState(False, "", "", None)
            if switch is None
            else SwitchState(
                switch.enabled, switch.reason, switch.changed_by, switch.changed_at
            ),
            by_status={status: count for status, count in counts},
            intros_waiting=int(waiting or 0),
            recent=[
                SpawnLine(
                    id=row.id,
                    name=row.name,
                    status=row.status,
                    step=row.step,
                    phase=row.queued_phase,
                    tries=f"{row.tries_used}/{row.tries_max}",
                    ticket=row.ticket,
                    failure=row.failure_reason,
                    genial=row.handle if row.persona_id else None,
                    intro=row.intro_status,
                    created_at=row.created_at,
                    updated_at=row.updated_at,
                )
                for row in rows
            ],
        )

    async def set_switch(self, enabled: bool, reason: str, by: str) -> None:
        reason = reason.strip()
        if not reason:
            raise ReasonRequired("A reason is required.")
        if len(reason) > MAX_REASON:
            raise ReasonRequired(f"A reason is at most {MAX_REASON} characters.")
        await self._queue.set_switch(enabled, reason=reason, by=by)
