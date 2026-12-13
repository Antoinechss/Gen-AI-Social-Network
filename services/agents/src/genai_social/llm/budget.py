"""Spending limits, checked before every paid call against the cost ledger only.

A call first reserves the most it could cost, as its event in the ledger; afterwards the
event is settled to the real cost. Reservations count as spent, so concurrent calls
can't overshoot together, and one that is never settled (crash, timeout) stays at its
worst case. Days and weeks (from Monday) are UTC.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Literal, Protocol
from uuid import NAMESPACE_URL, UUID, uuid5

from genai_social.agents.reasoning.ports import BudgetExceeded
from genai_social.llm.prices import Units

Category = Literal["llm", "embedding", "image", "video"]
CATEGORIES: tuple[Category, ...] = ("llm", "embedding", "image", "video")
MEDIA: tuple[Category, ...] = ("image", "video")


@dataclass(frozen=True)
class BudgetLimits:
    global_daily_eur: Decimal
    persona_daily_eur: Decimal
    media_weekly_eur: Decimal
    """Images and videos together. They count towards the daily limits too."""
    usd_to_eur: Decimal
    """Costs are in USD; they are compared with the limits at this rate."""
    spawn_daily_usd: Decimal = Decimal(30)
    """The spawn pool's daily limit, in USD (docs/plans/spawn-wiring.md): every call made for
    spawning a genial counts here and nowhere else, and no agent's call counts here."""
    spawn_cap_usd: Decimal = Decimal(4)
    """The most one spawn may cost, in USD, all its calls together."""
    spawned_monthly_eur: Decimal = Decimal("0.50")
    """What a spawned genial's daily life (replies, reflection: every call that isn't a post
    run) may cost in a calendar month, in EUR (ADR 0043). Its posts are limited by its
    entitlements instead, and it has no daily or media budget of its own."""


HOLD_STEP = "SpawnHold"
"""The ledger event that keeps room in the spawn pool for a spawn's remaining work (docs/plans/
spawn-wiring.md): taken when the spawner picks, drawn down by each of the spawn's calls
in the same step that reserves it, released when the spawn ends."""


def hold_id(spawn_id: UUID) -> UUID:
    return uuid5(NAMESPACE_URL, f"spawn-hold/{spawn_id}")


def hold_credit(hold_usd: Decimal, worst_case_usd: Decimal) -> Decimal:
    """How much of a spawn's hold a call uses up: the call's own worst case, never more
    than what is held."""
    return max(Decimal(0), min(hold_usd, worst_case_usd))


@dataclass(frozen=True)
class SpawnScope:
    """The spawn the calls being made are for."""

    spawn_id: UUID
    cap_usd: Decimal | None = None
    """This spawn's cap instead of the default: a remake adds to it."""


SPAWN_SCOPE: ContextVar[SpawnScope | None] = ContextVar("spawn_scope", default=None)


@contextmanager
def in_spawn(spawn_id: UUID, cap_usd: Decimal | None = None) -> Iterator[None]:
    """Every paid call made inside is a spawn's: the spawn pool's limits apply to it, not
    the agents' budgets, and its ledger event carries the spawn id."""
    token = SPAWN_SCOPE.set(SpawnScope(spawn_id, cap_usd))
    try:
        yield
    finally:
        SPAWN_SCOPE.reset(token)


@dataclass(frozen=True)
class CostReservation:
    """A call about to be sent, at its worst case."""

    call_id: UUID
    ts: datetime
    category: Category
    provider: str
    model: str
    tier: str | None
    persona_id: UUID | None
    """None for a call that is not an agent's (moderation of what humans post): only the
    global limits apply to it."""
    workflow_id: str | None
    run_id: str | None
    step: str
    worst_case_usd: Decimal
    langfuse_trace_id: str | None
    limits: BudgetLimits
    spawn_id: UUID | None = None
    """Set for a call made for spawning a genial: it is in the spawn pool, apart from the
    agents' budgets."""


@dataclass(frozen=True)
class Settlement:
    """What a call really cost."""

    units: Units
    cost_usd: Decimal
    """The provider's reported cost if there is one, otherwise ours."""
    computed_usd: Decimal | None
    """Our cost, from prices.toml; None if it couldn't be computed."""
    reported_usd: Decimal | None
    price_date: date | None
    mismatch: bool
    """Reported and computed costs are more than 5% apart."""


NOT_BILLED = Settlement(
    units=Units(),
    cost_usd=Decimal(0),
    computed_usd=Decimal(0),
    reported_usd=None,
    price_date=None,
    mismatch=False,
)


class CostLedger(Protocol):
    async def reserve(self, reservation: CostReservation) -> None:
        """Atomically check every limit and record the call's event. Raises
        BudgetExceeded (recording nothing) if one would be exceeded. Idempotent per
        call id: a call that already has its event is already counted."""
        ...

    async def spent(
        self, persona_id: UUID | None, at: datetime, spawn_id: UUID | None = None
    ) -> "Spent":
        """What counts against the limits at that time (`spawn_id`: and what that spawn
        has cost). Nothing is reserved."""
        ...

    async def settle(self, call_id: UUID, settlement: Settlement) -> None:
        """Replace the worst case with the real cost. Only the first settlement of a
        call counts."""
        ...


def day_start(at: datetime) -> datetime:
    return at.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def month_start(at: datetime) -> datetime:
    return day_start(at).replace(day=1)


POST_RUN_PREFIX = "post-"
"""A post run's workflow id starts with it (the schedules' and the entitlements')."""


def is_post_run(workflow_id: str | None) -> bool:
    return workflow_id is not None and workflow_id.startswith(POST_RUN_PREFIX)


def week_start(at: datetime) -> datetime:
    start = day_start(at)
    return start - timedelta(days=start.weekday())


@dataclass(frozen=True)
class Spent:
    """Totals in USD, reservations included."""

    global_today: Decimal
    """The agents' calls and the others that are no spawn's."""
    persona_today: Decimal
    media_this_week: Decimal
    spawn_today: Decimal = Decimal(0)
    """Every spawn's calls today: the pool."""
    spawn_total: Decimal = Decimal(0)
    """All the calls of the spawn being asked about, whenever they were made."""
    spawned: bool = False
    """The persona is a spawned genial: its posts come from entitlements."""
    daily_life_month: Decimal = Decimal(0)
    """A spawned genial's calls this month that were no post run's."""


def _check_spawn(reservation: CostReservation, spent: Spent) -> None:
    limits = reservation.limits
    for name, used, limit, resets in (
        (
            "spawn daily pool",
            spent.spawn_today,
            limits.spawn_daily_usd,
            "resets at 00:00 UTC",
        ),
        ("spawn cap", spent.spawn_total, limits.spawn_cap_usd, "for this spawn"),
    ):
        if used + reservation.worst_case_usd > limit:
            raise BudgetExceeded(
                f"{name}: USD {used:.4f} of {limit:.2f} used, and this "
                f"{reservation.step} call could cost up to USD "
                f"{reservation.worst_case_usd:.4f} ({resets})"
            )


def check_limits(reservation: CostReservation, spent: Spent) -> None:
    """A spawn's call meets the spawn pool's limits only; any other call meets the
    agents' (which never count a spawn's)."""
    if reservation.spawn_id is not None:
        _check_spawn(reservation, spent)
        return
    limits = reservation.limits
    daily, weekly = "resets at 00:00 UTC", "resets on Monday at 00:00 UTC"
    checks = [("global daily", spent.global_today, limits.global_daily_eur, daily)]
    if spent.spawned:
        # No daily or media budget of its own: a post is paid by its entitlement. What
        # isn't a post run is its daily life, and that has a small cap for the month.
        if not is_post_run(reservation.workflow_id):
            checks.append(
                (
                    "spawned genial monthly",
                    spent.daily_life_month,
                    limits.spawned_monthly_eur,
                    "resets on the 1st at 00:00 UTC",
                )
            )
    else:
        checks.append(
            ("persona daily", spent.persona_today, limits.persona_daily_eur, daily)
        )
        if reservation.category in MEDIA:
            checks.append(
                ("weekly media", spent.media_this_week, limits.media_weekly_eur, weekly)
            )
    cost_eur = reservation.worst_case_usd * limits.usd_to_eur
    for name, spent_usd, limit, resets in checks:
        spent_eur = spent_usd * limits.usd_to_eur
        if spent_eur + cost_eur > limit:
            raise BudgetExceeded(
                f"{name} budget: EUR {spent_eur:.4f} of {limit:.2f} used, and this "
                f"{reservation.step} call could cost up to EUR {cost_eur:.4f} "
                f"({resets})"
            )
