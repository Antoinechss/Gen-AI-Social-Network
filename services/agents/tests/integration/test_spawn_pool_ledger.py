"""The spawn pool in the real ledger: the limits are checked inside `reserve`, under its
advisory lock, so parallel calls (and parallel spawns) can't pass them together."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from genai_social.agents.reasoning.ports import BudgetExceeded
from genai_social.db.costs import PostgresCostLedger
from genai_social.db.engine import Sessions
from genai_social.llm.budget import BudgetLimits, CostReservation
from tests.integration.db import run_db, sql
from tests.integration.test_db_costs import LIMITS, MONDAY, PID, add_personas, call

pytestmark = pytest.mark.integration

AGENTS = replace(LIMITS, persona_daily_eur=Decimal(5))
POOL = replace(LIMITS, spawn_daily_usd=Decimal(5), spawn_cap_usd=Decimal(4))


def spawn_call(
    amount: str, spawn_id: UUID, limits: BudgetLimits = POOL, **changes: object
) -> CostReservation:
    return replace(
        call(amount, persona_id=None, category="video", limits=limits),  # type: ignore[arg-type]
        spawn_id=spawn_id,
        **changes,  # type: ignore[arg-type]
    )


async def tried(ledger: PostgresCostLedger, reservations: list[CostReservation]) -> int:
    """How many of them were accepted, all sent at the same time."""
    results = await asyncio.gather(
        *(ledger.reserve(r) for r in reservations), return_exceptions=True
    )
    assert all(r is None or isinstance(r, BudgetExceeded) for r in results)
    return sum(r is None for r in results)


def test_parallel_calls_of_one_spawn_stop_at_its_cap(db: str) -> None:
    sid = uuid4()

    async def scenario(sessions: Sessions) -> None:
        ledger = PostgresCostLedger(sessions)
        assert await tried(ledger, [spawn_call("1", sid) for _ in range(12)]) == 4

    run_db(db, scenario)
    [(count, total)] = sql(
        db,
        "SELECT count(*), sum(cost_usd) FROM agent.cost_events WHERE spawn_id = %s",
        sid,
    )
    assert (count, total) == (4, Decimal(4))


def test_parallel_spawns_stop_at_the_daily_pool(db: str) -> None:
    ids = [uuid4() for _ in range(3)]

    async def scenario(sessions: Sessions) -> None:
        ledger = PostgresCostLedger(sessions)
        calls = [spawn_call("1", sid) for sid in ids for _ in range(4)]
        assert await tried(ledger, calls) == 5  # the pool is USD 5, each spawn's cap 4
        # The next day has a pool again.
        tomorrow = [spawn_call("1", uuid4(), ts=MONDAY + timedelta(days=1))] * 1
        assert await tried(ledger, tomorrow) == 1

    run_db(db, scenario)


def test_the_pool_and_the_agents_budgets_do_not_touch(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        ledger = await add_personas(sessions)
        sid = uuid4()
        # The pool is full: an agent's call still passes.
        await ledger.reserve(spawn_call("4", sid))
        await ledger.reserve(spawn_call("1", uuid4()))
        with pytest.raises(BudgetExceeded):
            await ledger.reserve(spawn_call("1", uuid4()))
        await ledger.reserve(call("1.4", persona_id=PID, limits=AGENTS))
        # The agents' budgets are full (global daily EUR 1.5): a spawn is not affected
        # after the next day's pool opens.
        with pytest.raises(BudgetExceeded, match="global daily"):
            await ledger.reserve(call("0.2", persona_id=PID, limits=AGENTS))
        await ledger.reserve(spawn_call("1", uuid4(), ts=MONDAY + timedelta(days=1)))
        spent = await ledger.spent(PID, MONDAY)
        assert spent.global_today == Decimal("1.4")  # no spawn in it
        assert spent.spawn_today == Decimal(5)

    run_db(db, scenario)


def test_what_a_spawn_cost_counts_whenever_it_was_made(db: str) -> None:
    sid = uuid4()

    async def scenario(sessions: Sessions) -> None:
        ledger = PostgresCostLedger(sessions)
        sunday = MONDAY - timedelta(days=1)  # last week
        await ledger.reserve(spawn_call("3", sid, ts=sunday))
        with pytest.raises(BudgetExceeded, match="spawn cap"):
            await ledger.reserve(spawn_call("1.5", sid))
        await ledger.reserve(spawn_call("1", sid))  # exactly up to the cap
        spent = await ledger.spent(None, MONDAY, sid)
        assert spent.spawn_total == Decimal(4) and spent.spawn_today == Decimal(1)

    run_db(db, scenario)


def test_a_call_already_counted_is_not_counted_again(db: str) -> None:
    sid, first = uuid4(), None

    async def scenario(sessions: Sessions) -> None:
        nonlocal first
        ledger = PostgresCostLedger(sessions)
        first = spawn_call("3", sid)
        await ledger.reserve(first)
        await ledger.reserve(first)  # a retry of the same call id
        await ledger.reserve(spawn_call("1", sid))  # the cap still has room for it

    run_db(db, scenario)
    assert sql(db, "SELECT count(*) FROM agent.cost_events")[0][0] == 2
