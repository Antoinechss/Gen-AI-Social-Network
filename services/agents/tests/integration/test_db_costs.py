"""PostgresCostLedger (reservations, settlements, budgets, outcomes), and memories
stored when there's no budget to embed them."""

import asyncio
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest

from genai_social.admin.step_costs import step_costs
from genai_social.agents.reasoning.ports import (
    BudgetExceeded,
    TopicMatch,
    Vector,
    WorkflowRef,
)
from genai_social.agents.schemas.loop import PublishRequest
from genai_social.db.costs import PostgresCostLedger
from genai_social.db.engine import Sessions
from genai_social.db.memory import PostgresMemoryStore
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.video_days import PostgresVideoDays
from genai_social.fakes.embedder import FakeEmbedder
from genai_social.llm.budget import (
    NOT_BILLED,
    BudgetLimits,
    Category,
    CostReservation,
    Settlement,
)
from genai_social.llm.prices import Units
from tests.factories import renamed
from tests.helpers import OTHER_CHARACTER, THIRD_CHARACTER, plan
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration

PID = OTHER_CHARACTER.core.id
OTHER = renamed(THIRD_CHARACTER, "other", id=uuid4())
OID = OTHER.core.id
MONDAY = datetime(2026, 11, 30, 12, tzinfo=UTC)
RUN = WorkflowRef("post-nova_chef-1", "run-1")
LIMITS = BudgetLimits(
    global_daily_eur=Decimal("1.5"),
    persona_daily_eur=Decimal(1),
    media_weekly_eur=Decimal(2),
    usd_to_eur=Decimal(1),
)


def test_the_video_calendar_is_shared_and_capped(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        repo = PostgresPersonaRepository(sessions)
        third = renamed(THIRD_CHARACTER, "third", id=uuid4())
        for persona in (OTHER_CHARACTER, OTHER, third):
            await repo.upsert(persona)
        calendar, day = PostgresVideoDays(sessions), MONDAY.date()
        first, second = await asyncio.gather(
            calendar.claim(PID, day), calendar.claim(OID, day)
        )
        assert first and second and await calendar.claim(PID, day)  # still mine
        assert not await calendar.claim(third.core.id, day)  # two a day in all
        assert await calendar.claim(PID, day + timedelta(days=1))
        assert not await calendar.claim(PID, day + timedelta(days=2))  # two a week
        assert await calendar.claim(PID, day + timedelta(days=7))
        assert await calendar.this_week(PID, day + timedelta(days=3)) == (
            day,
            day + timedelta(days=1),
        )

    run_db(db, scenario)


def call(
    amount: str,
    persona_id: UUID = PID,
    category: Category = "llm",
    ts: datetime = MONDAY,
    limits: BudgetLimits = LIMITS,
    run: WorkflowRef | None = None,
) -> CostReservation:
    call_id = uuid4()
    return CostReservation(
        call_id=call_id,
        ts=ts,
        category=category,
        provider="anthropic",
        model="m",
        tier="frontier",
        persona_id=persona_id,
        workflow_id=run.workflow_id if run else None,
        run_id=run.run_id if run else None,
        step="Plan",
        worst_case_usd=Decimal(amount),
        langfuse_trace_id=call_id.hex,
        limits=limits,
    )


def settled(cost: str, **changes: Any) -> Settlement:
    settlement = Settlement(
        units=Units(tokens_in=1000, tokens_out=200),
        cost_usd=Decimal(cost),
        computed_usd=Decimal(cost),
        reported_usd=None,
        price_date=date(2026, 11, 1),
        mismatch=False,
    )
    return replace(settlement, **changes)


async def add_personas(sessions: Sessions) -> PostgresCostLedger:
    for persona in (OTHER_CHARACTER, OTHER):
        await PostgresPersonaRepository(sessions).upsert(persona)
    return PostgresCostLedger(sessions)


# --- Events ---


def test_an_event_holds_everything_about_its_call(db: str) -> None:
    reservation = call("0.9", run=RUN)
    settlement = settled(
        "0.0044",
        computed_usd=Decimal("0.004"),
        reported_usd=Decimal("0.0044"),
        mismatch=True,
    )

    async def scenario(sessions: Sessions) -> None:
        ledger = await add_personas(sessions)
        await ledger.reserve(reservation)
        await asyncio.to_thread(check_reserved)
        await ledger.settle(reservation.call_id, settlement)

    def check_reserved() -> None:
        assert sql(
            db, "SELECT cost_usd, units, settled_at, demo FROM agent.cost_events"
        ) == [(Decimal("0.9"), {}, None, False)]

    run_db(db, scenario)
    assert sql(
        db,
        "SELECT id, ts, category, provider, model, tier, persona_id, workflow_id, "
        "run_id, step, langfuse_trace_id FROM agent.cost_events",
    ) == [
        (
            reservation.call_id,
            MONDAY,
            "llm",
            "anthropic",
            "m",
            "frontier",
            PID,
            RUN.workflow_id,
            RUN.run_id,
            "Plan",
            reservation.call_id.hex,
        )
    ]
    assert sql(
        db,
        "SELECT units, cost_usd, computed_usd, reported_usd, price_date, mismatch, "
        "settled_at IS NOT NULL, outcome FROM agent.cost_events",
    ) == [
        (
            {"tokens_in": 1000, "tokens_out": 200},
            Decimal("0.0044"),
            Decimal("0.004"),
            Decimal("0.0044"),
            date(2026, 11, 1),
            True,
            True,
            None,
        )
    ]


def test_recording_a_call_again_changes_nothing(db: str) -> None:
    reservation = call("0.9")

    async def scenario(sessions: Sessions) -> None:
        ledger = await add_personas(sessions)
        await ledger.reserve(reservation)
        await ledger.reserve(reservation)  # counted once, so it still fits
        await ledger.settle(reservation.call_id, settled("0.1"))
        await ledger.settle(reservation.call_id, settled("0.7"))  # the first one wins
        await ledger.settle(reservation.call_id, NOT_BILLED)
        await ledger.reserve(reservation)  # doesn't go back to the worst case

    run_db(db, scenario)
    assert sql(db, "SELECT cost_usd FROM agent.cost_events") == [(Decimal("0.1"),)]


def test_the_same_call_recorded_at_the_same_time_has_one_event(db: str) -> None:
    reservation = call("0.9")

    async def scenario(sessions: Sessions) -> None:
        ledger = await add_personas(sessions)
        await asyncio.gather(*(ledger.reserve(reservation) for _ in range(8)))

    run_db(db, scenario)
    assert sql(db, "SELECT count(*) FROM agent.cost_events") == [(1,)]


# --- Budgets ---


def test_limits_apply_per_persona_globally_and_up_to_the_exact_amount(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        ledger = await add_personas(sessions)
        await ledger.reserve(call("1"))  # exactly the persona's limit
        with pytest.raises(BudgetExceeded, match="persona daily budget"):
            await ledger.reserve(call("0.01"))
        await ledger.reserve(call("0.5", OID))  # exactly the global limit
        with pytest.raises(BudgetExceeded, match="global daily budget"):
            await ledger.reserve(call("0.01", OID))

    run_db(db, scenario)
    assert sql(db, "SELECT count(*) FROM agent.cost_events") == [(2,)]


def test_settling_frees_the_difference_and_spend_survives_restarts(db: str) -> None:
    async def first_worker(sessions: Sessions) -> None:
        ledger = await add_personas(sessions)
        reservation = call("0.9")
        await ledger.reserve(reservation)
        await ledger.settle(reservation.call_id, settled("0.00000004"))
        await ledger.reserve(call("0.9"))  # never settled, e.g. a crash

    async def restarted_worker(sessions: Sessions) -> None:
        with pytest.raises(BudgetExceeded):
            await PostgresCostLedger(sessions).reserve(call("0.2"))

    run_db(db, first_worker)
    run_db(db, restarted_worker)
    assert sql(
        db,
        "SELECT cost_usd, settled_at IS NOT NULL FROM agent.cost_events "
        "ORDER BY cost_usd",
    ) == [(Decimal("0.0000000400"), True), (Decimal("0.9000000000"), False)]


def test_daily_budgets_reset_at_midnight_utc(db: str) -> None:
    last_second = MONDAY.replace(hour=23, minute=59, second=59)

    async def scenario(sessions: Sessions) -> None:
        ledger = await add_personas(sessions)
        await ledger.reserve(call("1", ts=last_second))
        with pytest.raises(BudgetExceeded):
            await ledger.reserve(call("1", ts=MONDAY))
        await ledger.reserve(call("1", ts=last_second + timedelta(seconds=1)))

    run_db(db, scenario)


def test_the_weekly_media_budget_covers_images_and_videos_until_monday(
    db: str,
) -> None:
    generous = replace(
        LIMITS, global_daily_eur=Decimal(100), persona_daily_eur=Decimal(100)
    )
    sunday = datetime(2026, 12, 6, 23, 59, 59, tzinfo=UTC)

    def media(amount: str, category: Category, ts: datetime) -> CostReservation:
        return call(amount, category=category, ts=ts, limits=generous)

    async def scenario(sessions: Sessions) -> None:
        ledger = await add_personas(sessions)
        before = MONDAY.replace(hour=0) - timedelta(seconds=1)
        await ledger.reserve(media("2", "video", before))  # last week's
        await ledger.reserve(media("50", "llm", MONDAY))  # not media
        await ledger.reserve(media("1.5", "video", MONDAY))
        await ledger.reserve(media("0.5", "image", sunday))  # exactly the limit
        for category in ("image", "video"):
            with pytest.raises(BudgetExceeded, match="weekly media budget.*Monday"):
                await ledger.reserve(media("0.01", category, sunday))
        await ledger.reserve(media("5", "llm", sunday))  # not limited by it
        await ledger.reserve(media("2", "video", sunday + timedelta(seconds=1)))

    run_db(db, scenario)


def test_media_also_counts_towards_the_daily_budgets(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        ledger = await add_personas(sessions)
        await ledger.reserve(call("0.9", category="video"))
        with pytest.raises(BudgetExceeded, match="persona daily budget"):
            await ledger.reserve(call("0.2"))

    run_db(db, scenario)


def test_the_guards_only_read_real_events_of_the_ledger(db: str) -> None:
    def insert(demo: bool) -> None:
        sql(
            db,
            "INSERT INTO agent.cost_events (id, ts, category, provider, model, "
            "persona_id, step, cost_usd, demo) "
            "VALUES (%s, %s, 'video', 'p', 'm', %s, 's', 1000, %s)",
            uuid4(),
            MONDAY,
            PID,
            demo,
        )

    async def scenario(sessions: Sessions) -> None:
        ledger = await add_personas(sessions)
        await asyncio.to_thread(insert, True)
        await ledger.reserve(call("0.1", category="video"))
        await asyncio.to_thread(insert, False)  # e.g. by another worker
        with pytest.raises(BudgetExceeded, match="global"):
            await ledger.reserve(call("0.1"))

    run_db(db, scenario)


def test_concurrent_reservations_cannot_overshoot_together(db: str) -> None:
    async def scenario(sessions: Sessions) -> list[None | BaseException]:
        await add_personas(sessions)
        ledgers = [PostgresCostLedger(sessions) for _ in range(12)]
        return await asyncio.gather(
            *(ledger.reserve(call("0.3")) for ledger in ledgers),
            return_exceptions=True,
        )

    results = run_db(db, scenario)
    assert results.count(None) == 3  # 3 x 0.3 fits in 1, 4 don't
    assert sum(isinstance(r, BudgetExceeded) for r in results) == 9
    assert sql(db, "SELECT sum(cost_usd) FROM agent.cost_events") == [(Decimal("0.9"),)]


def test_deleting_a_persona_keeps_its_spend_in_the_global_total(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        ledger = await add_personas(sessions)
        await ledger.reserve(call("1"))
        await asyncio.to_thread(
            sql, db, "DELETE FROM agent.personas WHERE id = %s", PID
        )
        with pytest.raises(BudgetExceeded, match="global"):
            await ledger.reserve(call("0.6", OID))

    run_db(db, scenario)


# --- Calls per day ---


def test_calls_on_day_counts_one_persona_one_step_one_utc_day(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        ledger = await add_personas(sessions)
        replies = call("0.01")
        reservations = [
            replace(replies, call_id=uuid4(), step="DraftReplies"),  # unsettled counts
            replace(replies, call_id=uuid4(), step="DraftReplies"),
            replace(replies, call_id=uuid4(), step="Plan"),  # another step
            replace(replies, call_id=uuid4(), step="DraftReplies", persona_id=OID),
            replace(
                replies,
                call_id=uuid4(),
                step="DraftReplies",
                ts=MONDAY + timedelta(days=1),
            ),
        ]
        for reservation in reservations:
            await ledger.reserve(reservation)
        assert await ledger.calls_on_day(PID, "DraftReplies", MONDAY) == 2
        assert await ledger.calls_on_day(OID, "DraftReplies", MONDAY) == 1
        assert (
            await ledger.calls_on_day(PID, "DraftReplies", MONDAY + timedelta(days=2))
            == 0
        )

    run_db(db, scenario)


# --- Outcomes ---


def outcomes(db: str) -> dict[object, object]:
    return dict(sql(db, "SELECT run_id, outcome FROM agent.cost_events"))  # type: ignore[arg-type]


def test_an_outcome_tags_every_event_of_its_run_only(db: str) -> None:
    same_workflow = WorkflowRef(RUN.workflow_id, "run-2")

    async def scenario(sessions: Sessions) -> None:
        ledger = await add_personas(sessions)
        settled_call = call("0.1", run=RUN)
        for reservation in (
            settled_call,
            call("0.1", run=RUN),  # unsettled, and from a retry
            call("0.1", run=same_workflow),
            call("0.1"),
        ):
            await ledger.reserve(reservation)
        await ledger.settle(settled_call.call_id, settled("0.1"))
        for _ in range(2):  # idempotent
            assert await ledger.tag_outcome(RUN, "dropped") == 2
        assert await ledger.tag_outcome(WorkflowRef("no", "calls"), "failed") == 0

    run_db(db, scenario)
    assert sql(
        db,
        "SELECT run_id, outcome, count(*) FROM agent.cost_events "
        "GROUP BY run_id, outcome ORDER BY run_id",
    ) == [("run-1", "dropped", 2), ("run-2", None, 1), (None, None, 1)]


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("published", "published"),
        ("rejected", "rejected"),
        ("pending_review", "failed"),
    ],
)
def test_a_reviewed_post_decides_the_outcome_of_a_run_that_failed_later(
    db: str, status: str, expected: str
) -> None:
    async def scenario(sessions: Sessions) -> None:
        ledger = await add_personas(sessions)
        await asyncio.to_thread(
            sql,
            db,
            "INSERT INTO platform.posts (id, persona_id, format, topic, caption, "
            "media_uri, status, published_at, workflow_id, workflow_run_id) VALUES "
            "(%s, %s, 'image', 't', 'c', 'm', %s, %s, %s, %s)",
            uuid4(),
            PID,
            status,
            MONDAY if status == "published" else None,
            RUN.workflow_id,
            RUN.run_id,
        )
        await ledger.reserve(call("0.1", run=RUN))
        await ledger.tag_outcome(RUN, "failed")

    run_db(db, scenario)
    assert outcomes(db) == {RUN.run_id: expected}


# --- Without budget ---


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


# --- Cost per step ---


def test_a_days_costs_are_split_by_run_and_step(db: str) -> None:
    other_run = WorkflowRef("engage-other-1", "run-2")
    plan_call = call("0.5", run=RUN)
    retry = call("0.25", run=RUN, ts=MONDAY + timedelta(seconds=1))
    elsewhere = call(
        "0.1", persona_id=OID, run=other_run, ts=MONDAY - timedelta(hours=1)
    )
    yesterday = call("0.3", run=RUN, ts=MONDAY - timedelta(days=1))

    async def scenario(sessions: Sessions) -> None:
        ledger = await add_personas(sessions)
        for reservation in (yesterday, elsewhere, plan_call, retry):
            await ledger.reserve(reservation)
        await ledger.settle(plan_call.call_id, settled("0.2"))
        rows = await step_costs(sessions, MONDAY.date(), demo=False)
        assert [
            (r.persona, r.step, r.calls, r.unsettled, r.cost_usd) for r in rows
        ] == [
            ("other", "Plan", 1, 1, Decimal("0.1")),
            (OTHER_CHARACTER.core.handle, "Plan", 2, 1, Decimal("0.45")),
        ]
        assert await step_costs(sessions, MONDAY.date(), demo=True) == []

    run_db(db, scenario)


def test_a_runs_steps_are_split_by_model_in_the_order_first_called(db: str) -> None:
    second = replace(
        call("0.2", run=RUN, ts=MONDAY + timedelta(seconds=5)), step="DraftText"
    )
    other_model = replace(
        call("0.1", run=RUN, ts=MONDAY + timedelta(seconds=2)), model="n"
    )
    first = call("0.3", run=RUN)

    async def scenario(sessions: Sessions) -> None:
        ledger = await add_personas(sessions)
        for reservation in (second, other_model, first):
            await ledger.reserve(reservation)
        await ledger.tag_outcome(RUN, "published")
        rows = await step_costs(sessions, MONDAY.date(), demo=False)
        assert [(r.step, r.model, r.outcome) for r in rows] == [
            ("Plan", "m", "published"),
            ("Plan", "n", "published"),
            ("DraftText", "m", "published"),
        ]

    run_db(db, scenario)
