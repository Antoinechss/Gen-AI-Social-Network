"""Daily spending limits, checked before every paid call.

A call first reserves the most it could cost; afterwards the reservation is settled
to the real cost. Reservations count as spent, so concurrent calls can't overshoot
together, and one that is never settled (crash, timeout) stays at its worst case.
Days are UTC.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from genai_social.agents.reasoning.ports import BudgetExceeded


@dataclass(frozen=True)
class SpendRequest:
    """The worst case of one call, and the limits it must fit in."""

    persona_id: UUID
    step: str
    model: str
    amount_eur: Decimal
    persona_limit_eur: Decimal
    global_limit_eur: Decimal


class SpendLedger(Protocol):
    async def reserve(self, request: SpendRequest) -> UUID:
        """Atomically check both limits for today and record the reservation.
        Raises BudgetExceeded (recording nothing) if either would be exceeded."""
        ...

    async def settle(self, reservation_id: UUID, amount_eur: Decimal) -> None:
        """Replace the reserved amount with the real cost (0 if nothing was billed)."""
        ...


def check_limits(
    request: SpendRequest, *, global_spent: Decimal, persona_spent: Decimal
) -> None:
    for scope, spent, limit in (
        ("global", global_spent, request.global_limit_eur),
        ("persona", persona_spent, request.persona_limit_eur),
    ):
        if spent + request.amount_eur > limit:
            raise BudgetExceeded(
                f"{scope} daily budget: EUR {spent:.4f} of {limit:.2f} used, and this "
                f"{request.step} call could cost up to EUR {request.amount_eur:.4f} "
                f"(resets at 00:00 UTC)"
            )
