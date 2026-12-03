"""Spending limits, checked before every paid call against the cost ledger only.

A call first reserves the most it could cost, as its event in the ledger; afterwards the
event is settled to the real cost. Reservations count as spent, so concurrent calls
can't overshoot together, and one that is never settled (crash, timeout) stays at its
worst case. Days and weeks (from Monday) are UTC.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Literal, Protocol
from uuid import UUID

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

    async def spent(self, persona_id: UUID | None, at: datetime) -> "Spent":
        """What counts against the limits at that time. Nothing is reserved."""
        ...

    async def settle(self, call_id: UUID, settlement: Settlement) -> None:
        """Replace the worst case with the real cost. Only the first settlement of a
        call counts."""
        ...


def day_start(at: datetime) -> datetime:
    return at.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def week_start(at: datetime) -> datetime:
    start = day_start(at)
    return start - timedelta(days=start.weekday())


@dataclass(frozen=True)
class Spent:
    """Totals in USD, reservations included."""

    global_today: Decimal
    persona_today: Decimal
    media_this_week: Decimal


def check_limits(reservation: CostReservation, spent: Spent) -> None:
    limits = reservation.limits
    daily, weekly = "resets at 00:00 UTC", "resets on Monday at 00:00 UTC"
    checks = [
        ("global daily", spent.global_today, limits.global_daily_eur, daily),
        ("persona daily", spent.persona_today, limits.persona_daily_eur, daily),
    ]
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
