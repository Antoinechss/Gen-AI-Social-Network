"""PostgresSpendLedger, and memories stored when there's no budget to embed them."""

import asyncio
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from genai_social.agents.reasoning.ports import BudgetExceeded, TopicMatch, Vector
from genai_social.agents.schemas.loop import PublishRequest
from genai_social.db.engine import Sessions
from genai_social.db.memory import PostgresMemoryStore
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.spend import PostgresSpendLedger
from genai_social.fakes.embedder import FakeEmbedder
from genai_social.llm.budget import SpendRequest
from tests.helpers import FACELESS, PARTIAL, plan
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration

PID = FACELESS.core.id
OTHER = PARTIAL.model_copy(
    update={"core": PARTIAL.core.model_copy(update={"id": uuid4(), "handle": "other"})}
)
MONDAY, TUESDAY = date(2026, 11, 30), date(2026, 12, 1)


def spend(
    amount: str, persona_id: UUID = PID, persona: str = "1", everyone: str = "1.5"
) -> SpendRequest:
    return SpendRequest(
        persona_id=persona_id,
        step="Plan",
        model="m",
        amount_eur=Decimal(amount),
        persona_limit_eur=Decimal(persona),
        global_limit_eur=Decimal(everyone),
    )


async def add_personas(sessions: Sessions) -> None:
    for persona in (FACELESS, OTHER):
        await PostgresPersonaRepository(sessions).upsert(persona)


def test_limits_apply_per_persona_globally_and_up_to_the_exact_amount(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        await add_personas(sessions)
        ledger = PostgresSpendLedger(sessions)
        await ledger.reserve(spend("1"))  # exactly the persona's limit
        with pytest.raises(BudgetExceeded, match="persona daily budget"):
            await ledger.reserve(spend("0.01"))
        await ledger.reserve(spend("0.5", OTHER.core.id))  # exactly the global limit
        with pytest.raises(BudgetExceeded, match="global daily budget"):
            await ledger.reserve(spend("0.01", OTHER.core.id))

    run_db(db, scenario)
    assert sql(db, "SELECT count(*) FROM agent.llm_spend") == [(2,)]


def test_settling_frees_the_difference_and_spend_survives_restarts(db: str) -> None:
    async def first_worker(sessions: Sessions) -> None:
        await add_personas(sessions)
        ledger = PostgresSpendLedger(sessions)
        reservation = await ledger.reserve(spend("0.9"))
        await ledger.settle(reservation, Decimal("0.00000004"))
        await ledger.reserve(spend("0.9"))  # never settled, e.g. a crash

    async def restarted_worker(sessions: Sessions) -> None:
        with pytest.raises(BudgetExceeded):
            await PostgresSpendLedger(sessions).reserve(spend("0.2"))

    run_db(db, first_worker)
    run_db(db, restarted_worker)
    assert sql(
        db,
        "SELECT amount_eur, settled_at IS NOT NULL FROM agent.llm_spend "
        "ORDER BY amount_eur",
    ) == [(Decimal("0.0000000400"), True), (Decimal("0.9000000000"), False)]


def test_budgets_reset_the_next_day(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        await add_personas(sessions)
        await PostgresSpendLedger(sessions, lambda: MONDAY).reserve(spend("1"))
        with pytest.raises(BudgetExceeded):
            await PostgresSpendLedger(sessions, lambda: MONDAY).reserve(spend("1"))
        await PostgresSpendLedger(sessions, lambda: TUESDAY).reserve(spend("1"))

    run_db(db, scenario)


def test_concurrent_reservations_cannot_overshoot_together(db: str) -> None:
    async def scenario(sessions: Sessions) -> list[UUID | BaseException]:
        await add_personas(sessions)
        ledgers = [PostgresSpendLedger(sessions) for _ in range(12)]
        return await asyncio.gather(
            *(ledger.reserve(spend("0.3")) for ledger in ledgers),
            return_exceptions=True,
        )

    results = run_db(db, scenario)
    assert sum(isinstance(r, UUID) for r in results) == 3  # 3 x 0.3 fits in 1, 4 don't
    assert sum(isinstance(r, BudgetExceeded) for r in results) == 9
    assert sql(db, "SELECT sum(amount_eur) FROM agent.llm_spend") == [(Decimal("0.9"),)]


def test_deleting_a_persona_keeps_its_spend_in_the_global_total(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        await add_personas(sessions)
        ledger = PostgresSpendLedger(sessions)
        await ledger.reserve(spend("1"))
        await asyncio.to_thread(
            sql, db, "DELETE FROM agent.personas WHERE id = %s", PID
        )
        with pytest.raises(BudgetExceeded, match="global"):
            await ledger.reserve(spend("0.6", OTHER.core.id))

    run_db(db, scenario)


class BrokeEmbedder:
    async def embed(self, texts: Sequence[str], *, persona_id: UUID) -> list[Vector]:
        raise BudgetExceeded("global daily budget: used up")


def test_approved_memories_survive_an_empty_budget_without_embeddings(db: str) -> None:
    request = PublishRequest(
        request_id=uuid4(),
        persona_id=PID,
        plan=plan("weekly meal prep"),
        media_uri="s3://m/a.mp4",
        caption="c",
        status="approved",
    )

    async def scenario(
        sessions: Sessions,
    ) -> tuple[tuple[str, ...], tuple[str, ...], tuple[TopicMatch, ...]]:
        await add_personas(sessions)
        broke = PostgresMemoryStore(sessions, BrokeEmbedder())
        await broke.record_post(request)
        await broke.log_life_event(PID, "Cooked all day")
        with pytest.raises(BudgetExceeded):  # a gate is never skipped silently
            await broke.similar_topics(PID, "weekly meal prep", 0.8)
        funded = PostgresMemoryStore(sessions, FakeEmbedder())
        return (
            await funded.recent_topics(PID, 5),
            await funded.life_events(PID),
            await funded.similar_topics(PID, "weekly meal prep", 0.8),
        )

    topics, events, similar = run_db(db, scenario)
    assert topics == ("weekly meal prep",)
    assert events == ("Cooked all day",)
    assert similar == ()  # unembedded posts are skipped, not an error
