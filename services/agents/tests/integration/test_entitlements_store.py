"""Entitlements and the claims on them, and a spawned genial's limits in the real ledger
(ADR 0043). Against a real Postgres, $0."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from genai_social.agents.reasoning.ports import BudgetExceeded
from genai_social.db.costs import PostgresCostLedger
from genai_social.db.engine import Sessions
from genai_social.db.entitlements import PostgresEntitlements
from genai_social.entitlements import WEEK, plan_grants, sparks_grant
from genai_social.llm.budget import BudgetLimits
from tests.integration.db import run_db, sql
from tests.integration.spawn_helpers import spawn, user
from tests.integration.test_db_costs import MONDAY, PID, add_personas, call

pytestmark = pytest.mark.integration

ROOMY = BudgetLimits(
    global_daily_eur=Decimal(100),
    persona_daily_eur=Decimal("0.01"),  # a house genial would be stopped at once
    media_weekly_eur=Decimal("0.01"),
    usd_to_eur=Decimal(1),
    spawned_monthly_eur=Decimal("0.50"),
)


async def spawned_genial(db: str, sessions: Sessions) -> tuple[UUID, UUID]:
    """A genial a spawn points at (not public yet), and that spawn."""
    await add_personas(sessions)
    spawn_id = await asyncio.to_thread(
        lambda: spawn(db, user(db), persona_id=PID, status="spawned")
    )
    return PID, spawn_id


def test_only_a_genial_a_spawn_points_at_is_spawned(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        store = PostgresEntitlements(sessions)
        await add_personas(sessions)
        assert not await store.is_spawned(PID)
        assert await store.spawned() == frozenset()
        await asyncio.to_thread(
            lambda: spawn(db, user(db), persona_id=PID, status="spawned")
        )
        assert await store.is_spawned(PID)
        assert await store.spawned() == frozenset({PID})

    run_db(db, scenario)


def test_the_live_ones_are_public_active_and_not_paused(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        store = PostgresEntitlements(sessions)
        await spawned_genial(db, sessions)
        await asyncio.to_thread(
            sql, db, "UPDATE agent.personas SET published_at = NULL WHERE id = %s", PID
        )
        assert await store.live() == []  # hidden until the intro is approved
        await asyncio.to_thread(
            sql, db, "UPDATE agent.personas SET published_at = now() WHERE id = %s", PID
        )
        assert await store.live() == [PID]
        await asyncio.to_thread(
            sql, db, "UPDATE agent.personas SET status = 'paused' WHERE id = %s", PID
        )
        assert await store.live() == []

    run_db(db, scenario)


def test_the_ticket_is_a_photo_a_week_for_four_weeks(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        store = PostgresEntitlements(sessions)
        pid, sid = await spawned_genial(db, sessions)
        # Nothing before the ticket: no entitlement, no post.
        assert await store.claim(pid, "run-0", MONDAY) is None
        assert await store.grant_ticket(pid, sid, MONDAY)
        assert not await store.grant_ticket(pid, sid, MONDAY)  # once per spawn

        assert await store.claim(pid, "run-1", MONDAY) == "photo"
        assert await store.claim(pid, "run-1", MONDAY) == "photo"  # a rewound plan
        assert await store.holds("run-1")
        assert await store.claim(pid, "run-2", MONDAY + timedelta(days=3)) is None
        # The next week of the ticket has a photo again, and so on to the fourth.
        for week in (1, 2, 3):
            key = f"run-w{week}"
            assert await store.claim(pid, key, MONDAY + WEEK * week) == "photo"
        assert await store.claim(pid, "run-late", MONDAY + WEEK * 4) is None  # over

    run_db(db, scenario)


def test_a_run_that_does_not_publish_gives_its_post_back(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        store = PostgresEntitlements(sessions)
        pid, sid = await spawned_genial(db, sessions)
        await store.grant_ticket(pid, sid, MONDAY)
        assert await store.claim(pid, "run-1", MONDAY) == "photo"
        assert await store.claim(pid, "run-2", MONDAY) is None
        assert await store.release("run-1", MONDAY)
        assert not await store.release("run-1", MONDAY)  # safe to repeat
        assert not await store.holds("run-1")  # its media is no longer paid for
        assert await store.claim(pid, "run-1", MONDAY) is None  # that run is over
        assert await store.claim(pid, "run-2", MONDAY) == "photo"

    run_db(db, scenario)


def test_a_plan_takes_the_place_of_the_ticket_while_it_runs_and_sparks_add_to_it(
    db: str,
) -> None:
    async def scenario(sessions: Sessions) -> None:
        store = PostgresEntitlements(sessions)
        pid, sid = await spawned_genial(db, sessions)
        await store.grant_ticket(pid, sid, MONDAY)
        await store.grant(pid, plan_grants("active", MONDAY, MONDAY + WEEK))
        # While the plan runs its posts are all there are (4 photos and 1 video): the ticket's
        # weekly photo does not add to them (ADR 0058).
        kinds = [await store.claim(pid, f"run-{n}", MONDAY) for n in range(6)]
        assert sorted(k for k in kinds if k) == ["photo"] * 4 + ["video"]
        assert kinds[-1] is None
        assert [line.kind for line in await store.lines(pid, MONDAY)].count(
            "photo"
        ) == 1
        # A Sparks video is on top, whenever, once.
        await store.grant(pid, [sparks_grant("video", "buy-1", MONDAY)])
        assert await store.claim(pid, "run-spark", MONDAY) == "video"
        assert await store.claim(pid, "run-spark-2", MONDAY) is None
        # When the plan has ended the ticket is back, with its own weeks.
        later = MONDAY + WEEK + timedelta(hours=1)
        assert await store.claim(pid, "run-after", later) == "photo"
        assert await store.claim(pid, "run-after-2", later) is None

    run_db(db, scenario)


def test_where_a_genial_stands(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        store = PostgresEntitlements(sessions)
        pid, sid = await spawned_genial(db, sessions)
        none = await store.standing(pid, MONDAY)
        assert (none.left, none.per_week, none.last_try) == (0, 0, None)
        await store.grant_ticket(pid, sid, MONDAY)
        await store.grant(pid, [sparks_grant("photo", "buy-1", MONDAY)])
        before = await store.standing(pid, MONDAY)
        assert (before.left, before.credits, before.per_week) == (2, 1, 1)
        await store.claim(pid, "run-1", MONDAY)  # the credit goes first
        await store.release("run-1", MONDAY)
        after = await store.standing(pid, MONDAY)
        # A released claim is still when it last tried.
        assert (after.left, after.last_try) == (2, MONDAY)

    run_db(db, scenario)


# --- The ledger ---


def test_a_spawned_genials_daily_life_stops_at_its_monthly_cap(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        pid, _ = await spawned_genial(db, sessions)
        ledger = PostgresCostLedger(sessions)
        engage = replace(call("0.30", pid, limits=ROOMY), workflow_id="engage-x-1")
        await ledger.reserve(engage)
        await ledger.reserve(
            replace(engage, call_id=uuid4(), worst_case_usd=Decimal("0.15"))
        )
        with pytest.raises(BudgetExceeded, match="spawned genial monthly"):
            await ledger.reserve(
                replace(engage, call_id=uuid4(), worst_case_usd=Decimal("0.10"))
            )
        # The month turns over.
        later = replace(engage, call_id=uuid4(), ts=MONDAY + timedelta(days=40))
        await ledger.reserve(later)

    run_db(db, scenario)


def test_a_post_run_of_a_spawned_genial_is_not_held_by_the_agents_budgets(
    db: str,
) -> None:
    async def scenario(sessions: Sessions) -> None:
        pid, _ = await spawned_genial(db, sessions)
        ledger = PostgresCostLedger(sessions)
        video = replace(
            call("3.9", pid, category="video", limits=ROOMY), workflow_id="post-made-1"
        )
        await ledger.reserve(video)  # the persona's day is EUR 0.01, and this is fine
        # What a post cost doesn't count against its daily life.
        engage = replace(call("0.45", pid, limits=ROOMY), workflow_id="engage-x-1")
        await ledger.reserve(engage)

    run_db(db, scenario)


def test_a_house_genial_keeps_its_budgets(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        ledger = await add_personas(sessions)
        with pytest.raises(BudgetExceeded, match="persona daily"):
            await ledger.reserve(call("0.50", PID, limits=ROOMY))

    run_db(db, scenario)
