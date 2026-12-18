"""Read side of the Costs page, from agent.cost_events.

The gauges use the same conditions as the budget guards (db/costs.py), so they always
agree. Everything is in UTC. Real and demo events are never mixed.
"""

import csv
import io
from calendar import monthrange
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.ext.asyncio import AsyncSession

from genai_social.db.agent_tables import CostEventRow, PersonaRow
from genai_social.db.costs import (
    media_in_week_of,
    not_spawn,
    on_day_of,
    only_spawn,
    total_usd,
)
from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import PostRow
from genai_social.db.spawn_tables import SpawnRow
from genai_social.llm.budget import (
    CATEGORIES,
    POST_RUN_PREFIX,
    day_start,
    month_start,
    week_start,
)

DAYS = 30
"""Days in the trend, the tables and the export, today included."""
TOP_RUNS = 10
WASTED = ("rejected", "dropped", "failed")
ZERO = Decimal(0)

Event = CostEventRow
ByCategory = Mapping[str, Decimal]


@dataclass(frozen=True)
class Caps:
    daily_eur: Decimal
    weekly_media_eur: Decimal
    usd_to_eur: Decimal
    persona_daily_eur: Decimal | None = None
    """Every persona's daily cap, instead of its own daily_budget_eur."""
    spawn_daily_usd: Decimal = Decimal(30)
    """The spawn pool's daily cap (docs/plans/spawn-wiring.md), in dollars."""
    spawned_monthly_eur: Decimal = Decimal("0.50")
    """What a spawned genial's daily life (replies, reflection) may cost a month: its posts
    are paid by its entitlements, and no agent budget applies to it."""


def level(share: Decimal) -> str:
    """The state of a budget, which decides its colour."""
    if share >= 1:
        return "reached"
    return "close" if share > Decimal("0.8") else "ok"


@dataclass(frozen=True)
class Gauge:
    name: str
    spent_eur: Decimal
    cap_eur: Decimal

    @property
    def share(self) -> Decimal:
        return self.spent_eur / self.cap_eur if self.cap_eur else ZERO

    @property
    def level(self) -> str:
        return level(self.share)


@dataclass(frozen=True)
class Day:
    day: date
    costs: ByCategory
    """In dollars, or in euros after `in_euros`."""

    @property
    def total(self) -> Decimal:
        return sum(self.costs.values(), ZERO)

    def in_euros(self, usd_to_eur: Decimal) -> "Day":
        return Day(self.day, {name: c * usd_to_eur for name, c in self.costs.items()})


@dataclass(frozen=True)
class PersonaCosts:
    name: str
    total: Decimal
    published: int
    """Published posts with paid calls."""
    budget_share: Decimal | None
    """Of its daily budget over the whole period; None if the persona was deleted."""

    @property
    def per_published(self) -> Decimal | None:
        return self.total / self.published if self.published else None

    @property
    def level(self) -> str:
        return level(self.budget_share or ZERO)


@dataclass(frozen=True)
class Waste:
    outcome: str
    cost: Decimal
    runs: int


@dataclass(frozen=True)
class RunCosts:
    workflow_id: str
    run_id: str
    persona: str
    started_at: datetime
    calls: int
    total: Decimal
    outcome: str | None
    trace_id: str | None
    """Of its most expensive traced call."""


@dataclass(frozen=True)
class ModelCosts:
    provider: str
    model: str
    category: str
    calls: int
    total: Decimal
    units: Mapping[str, Decimal]
    mismatches: int


@dataclass(frozen=True)
class PipelineRun:
    """What the text of one submitted post cost: models and embeddings, no media."""

    workflow_id: str
    started_at: datetime
    format: str
    calls: int
    cost: Decimal
    rework: Decimal
    """Model calls that a later call of the same step replaced."""


@dataclass(frozen=True)
class Comparison:
    """A persona's latest submitted post from each pipeline: checks after the media,
    then before it."""

    persona: str
    before: PipelineRun
    after: PipelineRun

    @property
    def change(self) -> Decimal | None:
        if not self.before.cost:
            return None
        return (self.after.cost - self.before.cost) / self.before.cost


@dataclass(frozen=True)
class SpawnLine:
    spawn_id: UUID
    calls: int
    cost: Decimal
    """Dollars, as billed (the worst case for calls not settled yet)."""
    last: datetime


@dataclass(frozen=True)
class SpawnCosts:
    """What spawning genials costs, apart from the agents' budgets: the whole page above
    is the agents' side."""

    today: Decimal
    week: Decimal
    month: Decimal
    gauge: Gauge
    """Today, against the pool's daily cap."""
    spawns: Sequence[SpawnLine]
    """The most expensive spawns of the last days."""
    unsettled: int


@dataclass(frozen=True)
class CostReport:
    totals: Mapping[str, ByCategory]
    """today, week and month -> category -> cost."""
    gauges: Sequence[Gauge]
    trend: Sequence[Day]
    personas: Sequence[PersonaCosts]
    waste: Sequence[Waste]
    post_costs: Decimal
    """Cost of every run that has an outcome, to put the waste in proportion."""
    runs: Sequence[RunCosts]
    models: Sequence[ModelCosts]
    unsettled: int
    """Calls still counted at their worst case."""
    unsettled_cost: Decimal
    mismatches: int = field(default=0)
    comparisons: Sequence[Comparison] = ()
    """Over all time, unlike the rest."""
    previous_waste_share: Decimal | None = None
    """Over the period before this one; None if no run had an outcome then."""
    spawn: SpawnCosts | None = None
    """Spawns have their own pool: none of the numbers above include them."""

    @property
    def wasted(self) -> Decimal:
        return sum((w.cost for w in self.waste), ZERO)

    @property
    def waste_share(self) -> Decimal | None:
        """Of what posts cost."""
        return self.wasted / self.post_costs if self.post_costs else None

    @property
    def main_gauges(self) -> Sequence[Gauge]:
        """Everyone, media, and the persona closest to its cap."""
        personas = sorted(self.gauges[2:], key=lambda g: g.share, reverse=True)
        return [*self.gauges[:2], *personas[:1]]


@dataclass(frozen=True)
class Spending(Gauge):
    days: int
    """Only days have an overall cap: longer periods' caps are derived from it."""


def spending(report: CostReport, caps: Caps, now: datetime) -> list[Spending]:
    """Today, this week and this month. Only days have an overall cap, so the others
    are compared with that cap times their number of days."""
    days = {"today": 1, "week": 7, "month": monthrange(now.year, now.month)[1]}
    names = {"today": "Today", "week": "This week", "month": "This month"}
    return [
        Spending(
            names[period],
            sum(report.totals[period].values(), ZERO) * caps.usd_to_eur,
            caps.daily_eur * count,
            count,
        )
        for period, count in days.items()
    ]


class CostStore(Protocol):
    async def report(self, now: datetime, *, demo: bool) -> CostReport: ...

    async def export(self, now: datetime, *, demo: bool) -> str:
        """The period's events as CSV, oldest first."""
        ...


def _by_category(rows: Iterable[tuple[str, Any]]) -> dict[str, Decimal]:
    costs = dict.fromkeys(CATEGORIES, ZERO) | {name: Decimal(c) for name, c in rows}
    return {str(name): cost for name, cost in costs.items()}


def _count_runs() -> Any:
    return func.count(func.distinct(Event.run_id))


class PostgresCostStore:
    def __init__(self, sessions: Sessions, caps: Caps) -> None:
        self._sessions = sessions
        self._caps = caps

    async def report(self, now: datetime, *, demo: bool) -> CostReport:
        since = day_start(now) - timedelta(days=DAYS - 1)
        recent = (Event.demo.is_(demo), Event.ts >= since, Event.ts <= now, not_spawn())
        async with self._sessions() as session:
            personas = {
                persona.id: persona
                for persona in await session.scalars(
                    select(PersonaRow).order_by(PersonaRow.handle)
                )
            }
            spawned = frozenset(
                persona_id
                for persona_id in await session.scalars(
                    select(SpawnRow.persona_id).where(SpawnRow.persona_id.is_not(None))
                )
                if persona_id is not None
            )
            health = (
                await session.execute(
                    select(
                        func.count().filter(Event.settled_at.is_(None)),
                        total_usd(Event.settled_at.is_(None)),
                        func.count().filter(Event.mismatch.is_(True)),
                        total_usd(Event.outcome.is_not(None)),
                    ).where(*recent)
                )
            ).one()
            return CostReport(
                totals=await self._totals(session, now, demo),
                gauges=await self._gauges(session, now, demo, personas, spawned),
                trend=await _trend(session, since, recent),
                personas=await _personas(
                    session, recent, personas, self._caps, spawned
                ),
                waste=await _waste(session, recent),
                post_costs=Decimal(health[3]),
                runs=await _runs(session, recent, personas),
                models=await _models(session, recent),
                unsettled=health[0],
                unsettled_cost=Decimal(health[1]),
                mismatches=health[2],
                spawn=await self._spawn(session, now, demo),
                comparisons=await _comparisons(session, demo, personas),
                previous_waste_share=await _waste_share(
                    session,
                    (
                        Event.demo.is_(demo),
                        Event.ts >= since - timedelta(days=DAYS),
                        Event.ts < since,
                        not_spawn(),
                    ),
                ),
            )

    async def _totals(
        self, session: AsyncSession, now: datetime, demo: bool
    ) -> dict[str, ByCategory]:
        today, week = day_start(now), week_start(now)
        month = today.replace(day=1)
        query = (
            select(
                Event.category,
                total_usd(Event.ts >= today),
                total_usd(Event.ts >= week),
                total_usd(Event.ts >= month),
            )
            .where(
                Event.demo.is_(demo),
                Event.ts >= min(week, month),
                Event.ts <= now,
                not_spawn(),
            )
            .group_by(Event.category)
        )
        rows = (await session.execute(query)).all()
        return {
            name: _by_category((row[0], row[index]) for row in rows)
            for index, name in enumerate(("today", "week", "month"), start=1)
        }

    async def _spawn(
        self, session: AsyncSession, now: datetime, demo: bool
    ) -> SpawnCosts:
        today, week = day_start(now), week_start(now)
        month = today.replace(day=1)
        since = today - timedelta(days=DAYS - 1)
        spawns = Event.spawn_id
        totals = (
            await session.execute(
                select(
                    total_usd(Event.ts >= today),
                    total_usd(Event.ts >= week),
                    total_usd(Event.ts >= month),
                    func.count().filter(Event.settled_at.is_(None)),
                ).where(
                    Event.demo.is_(demo),
                    only_spawn(),
                    Event.ts >= min(week, month),
                    Event.ts <= now,
                )
            )
        ).one()
        lines = [
            SpawnLine(spawn_id, calls, Decimal(cost), last)
            for spawn_id, calls, cost, last in await session.execute(
                select(spawns, func.count(), total_usd(), func.max(Event.ts))
                .where(Event.demo.is_(demo), only_spawn(), Event.ts >= since)
                .group_by(spawns)
                .order_by(total_usd().desc())
                .limit(10)
            )
            if spawn_id is not None
        ]
        rate, cap = self._caps.usd_to_eur, self._caps.spawn_daily_usd
        return SpawnCosts(
            today=Decimal(totals[0]),
            week=Decimal(totals[1]),
            month=Decimal(totals[2]),
            gauge=Gauge("Spawns, today", Decimal(totals[0]) * rate, cap * rate),
            spawns=lines,
            unsettled=int(totals[3]),
        )

    async def _gauges(
        self,
        session: AsyncSession,
        now: datetime,
        demo: bool,
        personas: Mapping[UUID, PersonaRow],
        spawned: frozenset[UUID],
    ) -> list[Gauge]:
        caps, rate = self._caps, self._caps.usd_to_eur
        today = on_day_of(now)
        everyone, media = (
            await session.execute(
                select(total_usd(today), total_usd(media_in_week_of(now))).where(
                    Event.demo.is_(demo), Event.ts >= week_start(now), not_spawn()
                )
            )
        ).one()
        by_persona = {
            persona_id: total
            for persona_id, total in (
                await session.execute(
                    select(Event.persona_id, total_usd())
                    .where(Event.demo.is_(demo), today, not_spawn())
                    .group_by(Event.persona_id)
                )
            ).all()
        }
        # A spawned genial has no daily or media budget (its posts are paid by its
        # entitlements): its daily life has a monthly cap. An archived genial has no gauge.
        life = {
            persona_id: total
            for persona_id, total in (
                await session.execute(
                    select(Event.persona_id, total_usd())
                    .where(
                        Event.demo.is_(demo),
                        Event.ts >= month_start(now),
                        not_spawn(),
                        Event.persona_id.in_(spawned),
                        or_(
                            Event.workflow_id.is_(None),
                            ~Event.workflow_id.startswith(POST_RUN_PREFIX),
                        ),
                    )
                    .group_by(Event.persona_id)
                )
            ).all()
        }
        return [
            Gauge("Everyone, today", Decimal(everyone) * rate, caps.daily_eur),
            Gauge("Media, this week", Decimal(media) * rate, caps.weekly_media_eur),
            *(
                Gauge(
                    f"@{persona.handle}, daily life this month",
                    Decimal(life.get(persona.id, 0)) * rate,
                    caps.spawned_monthly_eur,
                )
                if persona.id in spawned
                else Gauge(
                    f"@{persona.handle}, today",
                    Decimal(by_persona.get(persona.id, 0)) * rate,
                    _daily_budget(persona, caps),
                )
                for persona in personas.values()
                if persona.archived_at is None
            ),
        ]

    async def export(self, now: datetime, *, demo: bool) -> str:
        since = day_start(now) - timedelta(days=DAYS - 1)
        query = (
            select(Event, PersonaRow.handle)
            .outerjoin(PersonaRow, PersonaRow.id == Event.persona_id)
            .where(Event.demo.is_(demo), Event.ts >= since, Event.ts <= now)
            .order_by(Event.ts, Event.id)
        )
        async with self._sessions() as session:
            rows = (await session.execute(query)).all()
        return to_csv((event, handle) for event, handle in rows)


# --- Queries ---

Conditions = tuple[Any, ...]


def _daily_budget(persona: PersonaRow, caps: Caps) -> Decimal:
    return caps.persona_daily_eur or Decimal(
        str(persona.data["core"]["daily_budget_eur"])
    )


def _name(persona_id: UUID | None, personas: Mapping[UUID, PersonaRow]) -> str:
    persona = personas.get(persona_id) if persona_id else None
    return f"@{persona.handle}" if persona else "(deleted persona)"


async def _trend(
    session: AsyncSession, since: datetime, recent: Conditions
) -> list[Day]:
    day = func.date_trunc("day", Event.ts, "UTC").label("day")
    query = select(day, Event.category, total_usd()).where(*recent)
    costs: dict[date, list[tuple[str, Any]]] = {}
    for start, category, total in await session.execute(
        query.group_by(day, Event.category)
    ):
        costs.setdefault(day_start(start).date(), []).append((category, total))
    first = since.date()
    days = (first + timedelta(days=n) for n in range(DAYS))
    return [Day(d, _by_category(costs.get(d, []))) for d in days]


async def _personas(
    session: AsyncSession,
    recent: Conditions,
    personas: Mapping[UUID, PersonaRow],
    caps: Caps,
    spawned: frozenset[UUID],
) -> list[PersonaCosts]:
    query = (
        select(
            Event.persona_id,
            total_usd(),
            _count_runs().filter(Event.outcome == "published"),
        )
        .where(*recent)
        .group_by(Event.persona_id)
    )
    result = []
    for persona_id, total, published in await session.execute(query):
        persona = personas.get(persona_id)
        # No agent budget applies to a spawned genial: a share of it would mean nothing.
        budget = (
            _daily_budget(persona, caps) * DAYS
            if persona and persona.id not in spawned
            else None
        )
        result.append(
            PersonaCosts(
                name=_name(persona_id, personas),
                total=Decimal(total),
                published=published,
                budget_share=(
                    Decimal(total) * caps.usd_to_eur / budget if budget else None
                ),
            )
        )
    return sorted(result, key=lambda p: (-p.total, p.name))


async def _waste(session: AsyncSession, recent: Conditions) -> list[Waste]:
    query = (
        select(Event.outcome, total_usd(), _count_runs())
        .where(*recent, Event.outcome.in_(WASTED))
        .group_by(Event.outcome)
    )
    found = {
        outcome: Waste(outcome, Decimal(total), runs)
        for outcome, total, runs in await session.execute(query)
        if outcome is not None
    }
    return [found.get(outcome, Waste(outcome, ZERO, 0)) for outcome in WASTED]


async def _waste_share(session: AsyncSession, period: Conditions) -> Decimal | None:
    query = select(
        total_usd(Event.outcome.in_(WASTED)), total_usd(Event.outcome.is_not(None))
    ).where(*period)
    wasted, post_costs = (await session.execute(query)).one()
    return Decimal(wasted) / Decimal(post_costs) if post_costs else None


async def _runs(
    session: AsyncSession,
    recent: Conditions,
    personas: Mapping[UUID, PersonaRow],
) -> list[RunCosts]:
    traces = func.array_agg(
        aggregate_order_by(Event.langfuse_trace_id, Event.cost_usd.desc(), Event.id)
    ).filter(Event.langfuse_trace_id.is_not(None))
    # A run's calls are all for one persona.
    owners = func.array_agg(Event.persona_id)
    total = total_usd()
    query = (
        select(
            Event.workflow_id,
            Event.run_id,
            func.min(Event.ts),
            func.count(),
            total,
            func.max(Event.outcome),
            owners,
            traces,
        )
        .where(*recent, Event.workflow_id.is_not(None), Event.run_id.is_not(None))
        .group_by(Event.workflow_id, Event.run_id)
        .order_by(total.desc(), Event.workflow_id, Event.run_id)
        .limit(TOP_RUNS)
    )
    return [
        RunCosts(
            workflow_id=row[0] or "",  # never null: filtered in the query
            run_id=row[1] or "",
            persona=_name(row[6][0], personas),
            started_at=row[2],
            calls=row[3],
            total=Decimal(row[4]),
            outcome=row[5],
            trace_id=row[7][0] if row[7] else None,
        )
        for row in await session.execute(query)
    ]


UNITS = (
    "tokens_in",
    "tokens_out",
    "cache_read",
    "cache_write",
    "seconds",
    "audio_seconds",
    "images",
    "requests",
)


async def _models(session: AsyncSession, recent: Conditions) -> list[ModelCosts]:
    total = total_usd()
    units = [func.sum(Event.units[name].as_numeric(20, 4)) for name in UNITS]
    query: Select[Any] = (
        select(
            Event.provider,
            Event.model,
            Event.category,
            func.count(),
            total,
            func.count().filter(Event.mismatch.is_(True)),
            *units,
        )
        .where(*recent)
        .group_by(Event.provider, Event.model, Event.category)
        .order_by(total.desc(), Event.provider, Event.model)
    )
    return [
        ModelCosts(
            provider=row[0],
            model=row[1],
            category=row[2],
            calls=row[3],
            total=Decimal(row[4]),
            mismatches=row[5],
            units={
                name: Decimal(value)
                for name, value in zip(UNITS, row[6:], strict=True)
                if value
            },
        )
        for row in await session.execute(query)
    ]


NEW_PIPELINE_STEP = "TextCritique"
"""Only runs that check before generating media have this step."""
OLD_PIPELINE_STEP = "Critique"


async def _comparisons(
    session: AsyncSession, demo: bool, personas: Mapping[UUID, PersonaRow]
) -> list[Comparison]:
    position = func.row_number().over(
        partition_by=(Event.workflow_id, Event.run_id, Event.step),
        order_by=(Event.ts.desc(), Event.id),
    )
    calls = (
        select(
            Event.workflow_id,
            Event.run_id,
            Event.persona_id,
            Event.ts,
            Event.step,
            Event.category,
            Event.cost_usd,
            position.label("position"),
        )
        .where(
            Event.demo.is_(demo),
            Event.category.in_(("llm", "embedding")),
            not_spawn(),
        )
        .subquery()
    )
    replaced = and_(calls.c.position > 1, calls.c.category == "llm")
    is_new = func.bool_or(calls.c.step == NEW_PIPELINE_STEP)
    is_old = func.bool_or(calls.c.step == OLD_PIPELINE_STEP)
    started = func.min(calls.c.ts)
    query = (
        select(
            calls.c.persona_id,
            calls.c.workflow_id,
            started,
            PostRow.format,
            func.count(),
            func.sum(calls.c.cost_usd),
            func.coalesce(func.sum(calls.c.cost_usd).filter(replaced), 0),
            is_new,
        )
        # Only runs whose post was submitted for review.
        .join(
            PostRow,
            and_(
                PostRow.workflow_id == calls.c.workflow_id,
                PostRow.workflow_run_id == calls.c.run_id,
            ),
        )
        .where(calls.c.persona_id.is_not(None))
        .group_by(
            calls.c.persona_id, calls.c.workflow_id, calls.c.run_id, PostRow.format
        )
        .having(or_(is_new, is_old))
        .order_by(started)
    )
    latest: dict[tuple[UUID, bool], PipelineRun] = {}
    for persona_id, workflow_id, at, format_, count, cost, rework, new in (
        await session.execute(query)
    ).all():
        latest[persona_id, new] = PipelineRun(
            workflow_id=workflow_id,
            started_at=at,
            format=format_,
            calls=count,
            cost=Decimal(cost),
            rework=Decimal(rework),
        )
    return [
        Comparison(f"@{persona.handle}", latest[key, False], latest[key, True])
        for key, persona in personas.items()
        if (key, False) in latest and (key, True) in latest
    ]


# --- Export ---

CSV_COLUMNS = (
    "id",
    "ts",
    "category",
    "provider",
    "model",
    "tier",
    "persona_id",
    "persona",
    "workflow_id",
    "run_id",
    "step",
    *UNITS,
    "cost_usd",
    "computed_usd",
    "reported_usd",
    "price_date",
    "mismatch",
    "settled_at",
    "outcome",
    "langfuse_trace_id",
    "demo",
)


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return f"{value:f}"  # never in scientific notation
    text = str(value)
    # Spreadsheets would run text that starts like this as a formula.
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


def to_csv(rows: Iterable[tuple[CostEventRow, str | None]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(CSV_COLUMNS)
    for event, handle in rows:
        extra = {"persona": handle} | {name: event.units.get(name) for name in UNITS}
        writer.writerow(
            _cell(extra[name] if name in extra else getattr(event, name))
            for name in CSV_COLUMNS
        )
    return out.getvalue()
