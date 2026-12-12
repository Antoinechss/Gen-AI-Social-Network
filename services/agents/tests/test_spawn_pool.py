"""The spawn pool of the cost ledger: a spawn's calls have their own limits (a daily pool
and a cap per spawn), and never count in the agents' budgets, nor the agents' in the pool
(docs/plans/spawn-wiring.md, PR 3a). All offline."""

import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from genai_social.agents.reasoning.ports import BudgetExceeded
from genai_social.llm.budget import (
    SPAWN_SCOPE,
    BudgetLimits,
    CostReservation,
    Spent,
    check_limits,
    in_spawn,
)
from genai_social.llm.metering import PaidCalls
from genai_social.llm.prices import Units, load_price_book
from genai_social.llm.tracing import Usage
from genai_social.spawn.calls import SpawnCalls
from genai_social.spawn.run import spawn_uuid
from tests.fakes import FakeLedger, FakePersonas, FakeTracer
from tests.spawn_helpers import Lab, form, run

NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)
LIMITS = BudgetLimits(
    global_daily_eur=Decimal(15),
    persona_daily_eur=Decimal(6),
    media_weekly_eur=Decimal(45),
    usd_to_eur=Decimal(1),
    spawn_daily_usd=Decimal(30),
    spawn_cap_usd=Decimal(4),
)


def reservation(
    usd: str, spawn_id: UUID | None, limits: BudgetLimits = LIMITS
) -> CostReservation:
    call_id = uuid4()
    return CostReservation(
        call_id=call_id,
        ts=NOW,
        category="video",
        provider="fal",
        model="m",
        tier=None,
        persona_id=None,
        workflow_id=None,
        run_id=None,
        step="SpawnIntro",
        worst_case_usd=Decimal(usd),
        langfuse_trace_id=None,
        limits=limits,
        spawn_id=spawn_id,
    )


# --- The limits ---


def test_a_spawn_call_meets_the_pool_and_its_own_cap_only() -> None:
    sid = uuid4()
    check_limits(reservation("2.355", sid), Spent(Decimal(0), Decimal(0), Decimal(0)))
    # The agents' budgets are used up: a spawn call doesn't care.
    full = Spent(Decimal(99), Decimal(99), Decimal(999))
    check_limits(reservation("2.355", sid), full)
    with pytest.raises(BudgetExceeded, match="spawn cap"):
        check_limits(
            reservation("1", sid),
            Spent(0, 0, 0, spawn_total=Decimal("3.5")),  # type: ignore[arg-type]
        )
    with pytest.raises(BudgetExceeded, match="spawn daily pool"):
        check_limits(
            reservation("1", sid),
            Spent(0, 0, 0, spawn_today=Decimal("29.5")),  # type: ignore[arg-type]
        )
    check_limits(  # exactly up to a limit is allowed
        reservation("0.5", sid),
        Spent(0, 0, 0, spawn_today=Decimal("29.5"), spawn_total=Decimal("3.5")),  # type: ignore[arg-type]
    )


def test_an_agents_call_never_meets_the_pool() -> None:
    pool_full = Spent(Decimal(0), Decimal(0), Decimal(0), Decimal(30), Decimal(0))
    check_limits(reservation("1", None), pool_full)  # the pool is the spawns' only
    with pytest.raises(BudgetExceeded, match="global daily"):
        check_limits(reservation("16", None), Spent(Decimal(0), Decimal(0), Decimal(0)))


# --- PaidCalls and the scope ---


class Studio:
    def __init__(self) -> None:
        self.ledger = FakeLedger()
        self.calls = PaidCalls(
            ledger=self.ledger,
            prices=load_price_book(),
            personas=FakePersonas(),
            tracer=FakeTracer(),
            daily_budget_eur=Decimal(15),
            weekly_media_budget_eur=Decimal(45),
            usd_to_eur=Decimal(1),
            clock=lambda: NOW,
            spawn_daily_usd=Decimal(30),
            spawn_cap_usd=Decimal(4),
        )
        self.sent = 0

    async def call(self, usd: str) -> None:
        async def send() -> None:
            self.sent += 1

        await self.calls.run(
            category="video",
            persona_id=None,
            tier=None,
            step="SpawnIntro",
            model="fal/kling/v4/reference-to-video",
            worst_case=Units(),
            send=send,
            usage_of=lambda _: Usage(Units(), Decimal(usd)),
            worst_case_usd=Decimal(usd),
        )


def test_calls_inside_a_spawn_are_in_the_pool_with_its_id() -> None:
    studio, sid = Studio(), uuid4()
    with in_spawn(sid):
        run(studio.call("1"))
    [made] = studio.ledger.reservations.values()
    assert made.spawn_id == sid and made.limits.spawn_cap_usd == Decimal(4)
    assert SPAWN_SCOPE.get() is None  # the scope ends with the block
    run(studio.call("1"))
    assert {r.spawn_id for r in studio.ledger.reservations.values()} == {sid, None}


def test_the_cap_of_a_spawn_is_refused_before_anything_is_sent() -> None:
    studio, sid = Studio(), uuid4()
    with in_spawn(sid):
        run(studio.call("3.5"))
        with pytest.raises(BudgetExceeded, match="spawn cap"):
            run(studio.call("1"))
    assert studio.sent == 1  # the second was never sent
    with in_spawn(uuid4()):  # another spawn has its own cap
        run(studio.call("3.5"))


def test_a_bigger_cap_for_one_spawn_is_passed_in_its_scope() -> None:
    studio, sid = Studio(), uuid4()
    with in_spawn(sid, Decimal("6.5")):  # a remake's allowance
        run(studio.call("3.5"))
        run(studio.call("2.5"))
        with pytest.raises(BudgetExceeded):
            run(studio.call("1"))


def test_spawns_never_use_the_agents_budgets_and_the_agents_never_use_the_pool() -> (
    None
):
    studio = Studio()
    for _ in range(8):  # 8 spawns at USD 3.5: USD 28 of the pool's 30
        with in_spawn(uuid4()):
            run(studio.call("3.5"))
    with in_spawn(uuid4()), pytest.raises(BudgetExceeded, match="spawn daily pool"):
        run(studio.call("3.5"))
    for _ in range(3):  # the agents' EUR 15 is untouched by USD 28 of spawns
        run(studio.call("4"))
    assert sum(
        r.worst_case_usd for r in studio.ledger.reservations.values() if not r.spawn_id
    ) == Decimal(12)


def test_affordable_inside_a_spawn_is_a_question_to_the_pool() -> None:
    studio, sid = Studio(), uuid4()
    price = "fal/kling/v4/reference-to-video"
    units = Units(audio_seconds=Decimal(15))  # USD 2.355
    with in_spawn(sid):
        assert run(studio.calls.affords(uuid4(), price, units, margin_eur=Decimal(0)))
        run(studio.call("2"))
        assert not run(
            studio.calls.affords(uuid4(), price, units, margin_eur=Decimal(0))
        )  # 2 + 2.355 passes the cap of 4


# --- The pipeline's calls ---


def test_every_paid_call_of_a_spawn_run_is_tagged_with_its_run(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    assert lab.costs.spawn_id == spawn_uuid(made.run_id)
    lab.costs.spawn_id = None
    run(lab.spawner.looks(made))
    assert lab.costs.spawn_id == spawn_uuid(made.run_id)  # each step says it again


def test_a_spawn_calls_run_is_inside_the_pool() -> None:
    ledger, sid = FakeLedger(), uuid4()
    calls = SpawnCalls(
        ledger=ledger,
        prices=load_price_book(),
        personas=FakePersonas(),
        tracer=FakeTracer(),
        daily_budget_eur=Decimal(15),
        weekly_media_budget_eur=Decimal(45),
        usd_to_eur=Decimal(1),
        clock=lambda: NOW,
    )
    calls.spawn_id = sid

    async def send() -> None:
        return None

    run(
        calls.run(
            category="image",
            persona_id=None,
            tier=None,
            step="SpawnLook",
            model="fal/fal-ai/kling-image/o3/text-to-image",
            worst_case=Units(images=1),
            send=send,
            usage_of=lambda _: Usage(Units(images=1), None),
        )
    )
    [made] = ledger.reservations.values()
    assert made.spawn_id == sid
    assert [line.step for line in calls.lines] == ["SpawnLook"]


def test_a_run_id_is_its_uuid_or_a_stable_one_made_from_its_folder_name() -> None:
    assert spawn_uuid("20261212-134848-1e6f") == spawn_uuid("20261212-134848-1e6f")
    assert spawn_uuid("20261212-134848-1e6f") != spawn_uuid("20261212-134848-1e70")
    sid = uuid4()
    assert spawn_uuid(str(sid)) == sid


def test_parallel_calls_are_refused_past_the_cap_in_the_fake_ledger() -> None:
    studio, sid = Studio(), uuid4()

    async def many() -> list[object]:
        with in_spawn(sid):
            return await asyncio.gather(
                *(studio.call("1") for _ in range(8)), return_exceptions=True
            )

    results = run(many())
    assert sum(isinstance(r, BudgetExceeded) for r in results) == 4
    assert studio.sent == 4
