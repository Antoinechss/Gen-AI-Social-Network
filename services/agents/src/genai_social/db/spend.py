"""PostgresSpendLedger: daily spend in agent.llm_spend, shared by every worker."""

from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import ROUND_UP, Decimal
from uuid import UUID, uuid4

from sqlalchemy import func, select, update

from genai_social.db.agent_tables import LLMSpendRow
from genai_social.db.engine import Sessions
from genai_social.llm.budget import SpendRequest, check_limits

LOCK_KEY = 7_203_115_001
"""Arbitrary advisory lock id: one reservation at a time, across all workers."""
PRECISION = Decimal("1e-10")


def _today() -> date:
    return datetime.now(UTC).date()


class PostgresSpendLedger:
    def __init__(self, sessions: Sessions, today: Callable[[], date] = _today) -> None:
        self._sessions = sessions
        self._today = today

    async def reserve(self, request: SpendRequest) -> UUID:
        reservation_id = uuid4()
        amount = LLMSpendRow.amount_eur
        async with self._sessions.begin() as session:
            # Released on commit, so the next reservation sees this one.
            await session.execute(select(func.pg_advisory_xact_lock(LOCK_KEY)))
            day = self._today()
            spent = (
                await session.execute(
                    select(
                        func.coalesce(func.sum(amount), 0).label("everyone"),
                        func.coalesce(
                            func.sum(amount).filter(
                                LLMSpendRow.persona_id == request.persona_id
                            ),
                            0,
                        ).label("persona"),
                    ).where(LLMSpendRow.day == day)
                )
            ).one()
            check_limits(
                request,
                global_spent=Decimal(spent.everyone),
                persona_spent=Decimal(spent.persona),
            )
            session.add(
                LLMSpendRow(
                    id=reservation_id,
                    day=day,
                    persona_id=request.persona_id,
                    step=request.step,
                    model=request.model,
                    amount_eur=request.amount_eur.quantize(PRECISION, ROUND_UP),
                )
            )
        return reservation_id

    async def settle(self, reservation_id: UUID, amount_eur: Decimal) -> None:
        statement = (
            update(LLMSpendRow)
            .where(LLMSpendRow.id == reservation_id)
            .values(
                amount_eur=amount_eur.quantize(PRECISION, ROUND_UP),
                settled_at=func.now(),
            )
        )
        async with self._sessions.begin() as session:
            await session.execute(statement)
