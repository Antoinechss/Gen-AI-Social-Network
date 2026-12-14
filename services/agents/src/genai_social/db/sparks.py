"""A user's Sparks, as lines of `platform.sparks_ledger` (migration 0043; the API spends and
sells them, ADR 0044). The admin tool grants them here: on the alpha nobody can start a plan
or buy Sparks themselves."""

from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from genai_social.db.api_tables import SparksLedgerRow
from genai_social.db.engine import Sessions


class PostgresSparks:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def balance(self, user_id: UUID) -> int:
        async with self._sessions() as session:
            return int(
                await session.scalar(
                    select(func.coalesce(func.sum(SparksLedgerRow.delta), 0)).where(
                        SparksLedgerRow.user_id == user_id
                    )
                )
                or 0
            )

    async def grant(
        self, user_id: UUID, amount: int, ref: str, key: UUID | None = None
    ) -> bool:
        """Add `amount` Sparks (`ref` says why, for people to read). The same `key` again
        adds nothing and returns False (a form submitted twice)."""
        async with self._sessions.begin() as session:
            added = await session.scalar(
                insert(SparksLedgerRow)
                .values(
                    id=uuid4(),
                    user_id=user_id,
                    delta=amount,
                    reason="grant",
                    ref=ref,
                    idempotency_key=key,
                )
                .on_conflict_do_nothing()
                .returning(SparksLedgerRow.id)
            )
        return added is not None
