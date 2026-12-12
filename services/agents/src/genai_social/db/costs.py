"""PostgresCostLedger: every paid call, in agent.cost_events, shared by every worker.

The budgets read their totals here only. Demo events (dev/seed_costs.py) never count.
"""

from datetime import datetime, timedelta
from decimal import ROUND_UP, Decimal
from uuid import UUID

from sqlalchemy import ColumnElement, and_, false, func, literal, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from genai_social.agents.reasoning.ports import CostOutcome, WorkflowRef
from genai_social.db.agent_tables import CostEventRow
from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import PostRow
from genai_social.llm.budget import (
    MEDIA,
    CostReservation,
    Settlement,
    Spent,
    check_limits,
    day_start,
    week_start,
)

LOCK_KEY = 7_203_115_001
"""Arbitrary advisory lock id: one reservation at a time, across all workers."""
PRECISION = Decimal("1e-10")


def _exact(amount: Decimal) -> Decimal:
    return amount.quantize(PRECISION, ROUND_UP)


def total_usd(*conditions: ColumnElement[bool]) -> ColumnElement[Decimal]:
    """Sum of the events that meet all conditions; 0 if there are none."""
    amount = func.sum(CostEventRow.cost_usd)
    return func.coalesce(amount.filter(and_(*conditions)) if conditions else amount, 0)


def on_day_of(at: datetime) -> ColumnElement[bool]:
    start = day_start(at)
    return and_(CostEventRow.ts >= start, CostEventRow.ts < start + timedelta(days=1))


def not_spawn() -> ColumnElement[bool]:
    """The agents' side of the ledger: a spawn's calls have their own pool."""
    return CostEventRow.spawn_id.is_(None)


def only_spawn() -> ColumnElement[bool]:
    return CostEventRow.spawn_id.is_not(None)


def media_in_week_of(at: datetime) -> ColumnElement[bool]:
    start = week_start(at)
    return and_(
        CostEventRow.category.in_(MEDIA),
        CostEventRow.ts >= start,
        CostEventRow.ts < start + timedelta(days=7),
    )


async def _spent(
    session: AsyncSession,
    persona_id: UUID | None,
    at: datetime,
    spawn_id: UUID | None = None,
) -> Spent:
    today = on_day_of(at)
    # `persona_id IS NULL` would count every call that isn't an agent's.
    mine = false() if persona_id is None else CostEventRow.persona_id == persona_id
    row = (
        await session.execute(
            select(
                total_usd(today, not_spawn()),
                total_usd(today, mine, not_spawn()),
                total_usd(media_in_week_of(at), not_spawn()),
                total_usd(today, only_spawn()),
            ).where(
                CostEventRow.ts >= week_start(at),  # never after the start of the day
                CostEventRow.demo.is_(False),
            )
        )
    ).one()
    # One spawn's whole cost, whenever it was made: a spawn can span a week's start.
    total = (
        0
        if spawn_id is None
        else await session.scalar(
            select(total_usd(CostEventRow.spawn_id == spawn_id)).where(
                CostEventRow.demo.is_(False)
            )
        )
    )
    today_all, today_persona, week_media, today_spawn = (Decimal(a) for a in row)
    return Spent(today_all, today_persona, week_media, today_spawn, Decimal(total or 0))


class PostgresCostLedger:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def reserve(self, reservation: CostReservation) -> None:
        async with self._sessions.begin() as session:
            # Released on commit, so the next reservation sees this one.
            await session.execute(select(func.pg_advisory_xact_lock(LOCK_KEY)))
            if await session.get(CostEventRow, reservation.call_id) is not None:
                return
            spent = await _spent(
                session, reservation.persona_id, reservation.ts, reservation.spawn_id
            )
            check_limits(reservation, spent)
            session.add(
                CostEventRow(
                    id=reservation.call_id,
                    ts=reservation.ts,
                    category=reservation.category,
                    provider=reservation.provider,
                    model=reservation.model,
                    tier=reservation.tier,
                    persona_id=reservation.persona_id,
                    workflow_id=reservation.workflow_id,
                    run_id=reservation.run_id,
                    spawn_id=reservation.spawn_id,
                    step=reservation.step,
                    cost_usd=_exact(reservation.worst_case_usd),
                    langfuse_trace_id=reservation.langfuse_trace_id,
                )
            )

    async def spent(
        self, persona_id: UUID | None, at: datetime, spawn_id: UUID | None = None
    ) -> Spent:
        async with self._sessions() as session:
            return await _spent(session, persona_id, at, spawn_id)

    async def settle(self, call_id: UUID, settlement: Settlement) -> None:
        computed, reported = settlement.computed_usd, settlement.reported_usd
        statement = (
            update(CostEventRow)
            .where(CostEventRow.id == call_id, CostEventRow.settled_at.is_(None))
            .values(
                units=settlement.units.as_json(),
                cost_usd=_exact(settlement.cost_usd),
                computed_usd=None if computed is None else _exact(computed),
                reported_usd=None if reported is None else _exact(reported),
                price_date=settlement.price_date,
                mismatch=settlement.mismatch,
                settled_at=func.now(),
            )
        )
        async with self._sessions.begin() as session:
            await session.execute(statement)

    async def calls_on_day(
        self, persona_id: UUID | None, step: str, at: datetime
    ) -> int:
        """Today's calls of a step; with no persona, those that are no agent's."""
        async with self._sessions() as session:
            return int(
                await session.scalar(
                    select(func.count())
                    .select_from(CostEventRow)
                    .where(
                        CostEventRow.persona_id.is_(None)
                        if persona_id is None
                        else CostEventRow.persona_id == persona_id,
                        CostEventRow.step == step,
                        CostEventRow.demo.is_(False),
                        on_day_of(at),
                    )
                )
                or 0
            )

    async def tag_outcome(self, run: WorkflowRef, outcome: CostOutcome) -> int:
        """Tag all of a run's events, and return how many there are. If the run's post
        was published or rejected, that's its outcome: a run can still fail after
        publishing its post, for instance while saving it to memory."""
        reviewed = (
            select(PostRow.status)
            .where(
                PostRow.workflow_id == run.workflow_id,
                PostRow.workflow_run_id == run.run_id,
                PostRow.status.in_(("published", "rejected")),
            )
            .limit(1)
            .scalar_subquery()
        )
        statement = (
            update(CostEventRow)
            .where(
                CostEventRow.workflow_id == run.workflow_id,
                CostEventRow.run_id == run.run_id,
            )
            .values(outcome=func.coalesce(reviewed, literal(outcome)))
            .returning(CostEventRow.id)
            .execution_options(synchronize_session=False)
        )
        async with self._sessions.begin() as session:
            return len((await session.scalars(statement)).all())
