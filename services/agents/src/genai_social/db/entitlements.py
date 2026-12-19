"""PostgresEntitlements: the lines a spawned genial may post from, and the claims on them
(ADR 0043). One claim at a time per database, under an advisory lock, like the cost ledger."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import ColumnElement, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from genai_social.db.agent_tables import CostEventRow, PersonaPauseRow, PersonaRow
from genai_social.db.engine import Sessions
from genai_social.db.spawn_tables import (
    EntitlementClaimRow,
    GenialEntitlementRow,
    SpawnRow,
)
from genai_social.entitlements import (
    Grant,
    Kind,
    Line,
    Standing,
    choose,
    lost_post_retry,
    plan_grants,
    ticket_grants,
    week_of,
)

LOCK_KEY = 7_203_115_002
"""Arbitrary advisory lock id, apart from the cost ledger's."""


def _running(now: datetime) -> list[ColumnElement[bool]]:
    return [
        GenialEntitlementRow.valid_from <= now,
        (GenialEntitlementRow.valid_until.is_(None))
        | (GenialEntitlementRow.valid_until > now),
    ]


def _row(persona_id: UUID, grant: Grant) -> GenialEntitlementRow:
    return GenialEntitlementRow(
        id=uuid4(),
        persona_id=persona_id,
        kind=grant.kind,
        per_week=grant.per_week,
        credits=grant.credits,
        source=grant.source,
        source_ref=grant.source_ref,
        valid_from=grant.valid_from,
        valid_until=grant.valid_until,
    )


class PostgresEntitlements:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    # --- Who is spawned ---

    async def is_spawned(self, persona_id: UUID) -> bool:
        """A genial a person spawned: its posts come from entitlements, not from a cadence
        and the agents' budgets."""
        async with self._sessions() as session:
            return (
                await session.scalar(
                    select(SpawnRow.id)
                    .where(SpawnRow.persona_id == persona_id)
                    .limit(1)
                )
            ) is not None

    async def spawned(self) -> frozenset[UUID]:
        """Every spawned genial (the schedules' sync leaves its posts to entitlements)."""
        async with self._sessions() as session:
            return frozenset(
                await session.scalars(
                    select(SpawnRow.persona_id).where(SpawnRow.persona_id.is_not(None))
                )
            )

    async def live(self) -> list[UUID]:
        """The spawned genials that are public and active: the ones that may be due."""
        async with self._sessions() as session:
            return list(
                await session.scalars(
                    select(PersonaRow.id)
                    .join(SpawnRow, SpawnRow.persona_id == PersonaRow.id)
                    .where(
                        PersonaRow.published_at.is_not(None),
                        PersonaRow.status == "active",
                        PersonaRow.archived_at.is_(None),
                        PersonaRow.id.not_in(select(PersonaPauseRow.persona_id)),
                    )
                )
            )

    # --- Lines ---

    async def grant_ticket(
        self, persona_id: UUID, spawn_id: UUID, now: datetime
    ) -> bool:
        async with self._sessions.begin() as session:
            await session.execute(select(func.pg_advisory_xact_lock(LOCK_KEY)))
            written = await session.scalar(
                select(GenialEntitlementRow.id)
                .where(
                    GenialEntitlementRow.persona_id == persona_id,
                    GenialEntitlementRow.source == "ticket",
                    GenialEntitlementRow.source_ref == str(spawn_id),
                )
                .limit(1)
            )
            if written is not None:
                return False
            for grant in ticket_grants(spawn_id, now):
                session.add(_row(persona_id, grant))
            return True

    async def grant(self, persona_id: UUID, grants: Sequence[Grant]) -> None:
        async with self._sessions.begin() as session:
            for grant in grants:
                session.add(_row(persona_id, grant))

    async def start_plan(
        self, persona_id: UUID, plan: str, now: datetime, days: int, ref: str
    ) -> None:
        """Start `plan` now for `days`, in place of the one that runs (its lines end now,
        not deleted: the claims on them stay true). What the API does for a purchase, and
        the admin tool for a grant; `ref` is for people to read, and must stay the plan's
        name, which the API reads back."""
        async with self._sessions.begin() as session:
            running = [
                GenialEntitlementRow.persona_id == persona_id,
                GenialEntitlementRow.source == "plan",
                *_running(now),
            ]
            # A line that only began this instant never ran: it can't end at its start.
            await session.execute(
                delete(GenialEntitlementRow).where(
                    *running, GenialEntitlementRow.valid_from >= now
                )
            )
            await session.execute(
                update(GenialEntitlementRow)
                .where(*running, GenialEntitlementRow.valid_from < now)
                .values(valid_until=now)
            )
            for grant in plan_grants(plan, now, now + timedelta(days=days), ref):
                session.add(_row(persona_id, grant))

    async def running_plan(
        self, persona_id: UUID, now: datetime
    ) -> tuple[str, datetime] | None:
        """The plan that runs now (its name and when it ends), if any."""
        async with self._sessions() as session:
            row = (
                await session.execute(
                    select(
                        GenialEntitlementRow.source_ref,
                        func.max(GenialEntitlementRow.valid_until),
                    )
                    .where(
                        GenialEntitlementRow.persona_id == persona_id,
                        GenialEntitlementRow.source == "plan",
                        *_running(now),
                    )
                    .group_by(GenialEntitlementRow.source_ref)
                    .limit(1)
                )
            ).first()
        if row is None or row[0] is None or row[1] is None:
            return None
        return row[0], row[1]

    async def _lines(
        self, session: AsyncSession, persona_id: UUID, now: datetime
    ) -> list[Line]:
        rows = (
            await session.scalars(
                select(GenialEntitlementRow).where(
                    GenialEntitlementRow.persona_id == persona_id, *_running(now)
                )
            )
        ).all()
        if any(row.source == "plan" for row in rows):
            # A plan runs: its posts are all there are. The ticket's weekly photo does not
            # add to them (exactly a photo and a video a day on Superstar), and is back, with
            # what is left of its weeks, when the plan ends (ADR 0058).
            rows = [row for row in rows if row.source != "ticket"]
        lines: list[Line] = []
        for row in rows:
            kind: Kind = "video" if row.kind == "video" else "photo"
            counted = [
                EntitlementClaimRow.entitlement_id == row.id,
                EntitlementClaimRow.released_at.is_(None),
            ]
            if row.per_week is not None:
                start, end = week_of(row.valid_from, now)
                counted += [
                    EntitlementClaimRow.claimed_at >= start,
                    EntitlementClaimRow.claimed_at < end,
                ]
            used = int(
                await session.scalar(
                    select(func.count())
                    .select_from(EntitlementClaimRow)
                    .where(*counted)
                )
                or 0
            )
            lines.append(
                Line(
                    id=row.id,
                    kind=kind,
                    weekly=row.per_week is not None,
                    left=max(0, (row.per_week or row.credits or 0) - used),
                    per_week=row.per_week or 0,
                )
            )
        return lines

    async def lines(self, persona_id: UUID, now: datetime) -> list[Line]:
        """The lines running now, with what is left of each (the admin tool shows them)."""
        async with self._sessions() as session:
            return await self._lines(session, persona_id, now)

    async def standing(self, persona_id: UUID, now: datetime) -> Standing:
        async with self._sessions() as session:
            lines = await self._lines(session, persona_id, now)
            last = await session.scalar(
                select(func.max(EntitlementClaimRow.claimed_at)).where(
                    EntitlementClaimRow.persona_id == persona_id
                )
            )
            runs = (
                await session.execute(
                    select(CostEventRow.outcome, func.max(CostEventRow.ts))
                    .where(
                        CostEventRow.persona_id == persona_id,
                        CostEventRow.workflow_id.like("post-%"),
                        CostEventRow.outcome.is_not(None),
                        CostEventRow.demo.is_(False),
                    )
                    .group_by(CostEventRow.run_id, CostEventRow.outcome)
                    .order_by(func.max(CostEventRow.ts).desc())
                    .limit(2)
                )
            ).all()
        return Standing(
            left=sum(line.left for line in lines),
            credits=sum(line.left for line in lines if not line.weekly),
            per_week=sum(line.per_week for line in lines),
            last_try=last,
            retry=lost_post_retry([(o, t) for o, t in runs if o and t], now),
        )

    # --- Claims ---

    async def claim(
        self, persona_id: UUID, run_key: str, now: datetime, big: bool | None = None
    ) -> Kind | None:
        """Take one post from a line for this run, or None if there is none left. The same
        run asking again gets its claim back (a rewound plan), and never a second one."""
        async with self._sessions.begin() as session:
            await session.execute(select(func.pg_advisory_xact_lock(LOCK_KEY)))
            mine = await session.get(EntitlementClaimRow, run_key)
            if mine is not None:
                if mine.released_at is not None:
                    return None  # the run was ended already
                return "video" if mine.kind == "video" else "photo"
            line = choose(await self._lines(session, persona_id, now), big)
            if line is None:
                return None
            session.add(
                EntitlementClaimRow(
                    run_key=run_key,
                    entitlement_id=line.id,
                    persona_id=persona_id,
                    kind=line.kind,
                    claimed_at=now,
                )
            )
            return line.kind

    async def holds(self, run_key: str) -> bool:
        """Whether this run still has its claim (paid media is only made if it does)."""
        async with self._sessions() as session:
            row = await session.get(EntitlementClaimRow, run_key)
            return row is not None and row.released_at is None

    async def release(self, run_key: str, now: datetime) -> bool:
        """The run didn't end published: its line is whole again. Safe to repeat."""
        async with self._sessions.begin() as session:
            done = await session.execute(
                update(EntitlementClaimRow)
                .where(
                    EntitlementClaimRow.run_key == run_key,
                    EntitlementClaimRow.released_at.is_(None),
                )
                .values(released_at=now)
            )
        return bool(done.rowcount)  # type: ignore[attr-defined]
