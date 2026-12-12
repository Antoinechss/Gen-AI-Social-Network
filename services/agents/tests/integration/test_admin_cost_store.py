"""The Costs page's queries, and its demo data."""

import csv
import io
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from psycopg.types.json import Jsonb

from genai_social.admin.costs import Caps, CostReport, PostgresCostStore
from genai_social.db.costs import PostgresCostLedger
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.dev.seed import seed
from genai_social.dev.seed_costs import clear, seed_costs
from tests.factories import renamed
from tests.helpers import OTHER_CHARACTER, THIRD_CHARACTER
from tests.integration.db import run_db, sql
from tests.integration.test_db_costs import call

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 2, 12, tzinfo=UTC)  # a Wednesday
TODAY = NOW.replace(hour=0)
MONDAY = TODAY - timedelta(days=2)
DECEMBER = TODAY.replace(day=1)
FIRST_DAY = TODAY - timedelta(days=29)
SECOND = timedelta(seconds=1)
CAPS = Caps(Decimal("1.5"), Decimal(5), Decimal("0.5"))

PID, HANDLE = OTHER_CHARACTER.core.id, OTHER_CHARACTER.core.handle
OTHER = renamed(THIRD_CHARACTER, "other", id=uuid4(), daily_budget_eur=0.5)
OID = OTHER.core.id


@pytest.fixture
def ledger(db: str) -> str:
    """The database, with two personas."""

    async def add(sessions: Sessions) -> None:
        for persona in (OTHER_CHARACTER, OTHER):
            await PostgresPersonaRepository(sessions).upsert(persona)

    run_db(db, add)
    return db


def event(db: str, cost: str, ts: datetime = NOW, **values: Any) -> UUID:
    event_id = uuid4()
    row = {
        "id": event_id,
        "ts": ts,
        "category": "llm",
        "provider": "anthropic",
        "model": "m",
        "persona_id": PID,
        "step": "Plan",
        "cost_usd": Decimal(cost),
        "settled_at": ts,
    } | values
    if "units" in row:
        row["units"] = Jsonb(row["units"])
    marks = ", ".join(["%s"] * len(row))
    sql(
        db,
        f"INSERT INTO agent.cost_events ({', '.join(row)}) VALUES ({marks})",
        *row.values(),
    )
    return event_id


def report(db: str, now: datetime = NOW, demo: bool = False) -> CostReport:
    async def scenario(sessions: Sessions) -> CostReport:
        return await PostgresCostStore(sessions, CAPS).report(now, demo=demo)

    return run_db(db, scenario)


def total(amounts: Any) -> Decimal:
    return sum(amounts.values(), Decimal(0))


# --- Totals, trend and gauges ---


def test_totals_start_at_midnight_on_monday_and_on_the_first(ledger: str) -> None:
    for cost, ts in (
        ("1", TODAY),
        ("2", TODAY - SECOND),
        ("4", DECEMBER),
        ("8", DECEMBER - SECOND),  # this week, but last month
        ("16", MONDAY),
        ("32", MONDAY - SECOND),
        ("64", NOW + SECOND),  # not yet
    ):
        event(ledger, cost, ts)
    event(ledger, "0.5", category="video")
    totals = report(ledger).totals
    assert totals["today"] == {
        "llm": Decimal(1),
        "embedding": Decimal(0),
        "image": Decimal(0),
        "video": Decimal("0.5"),
    }
    assert total(totals["week"]) == Decimal("31.5")
    assert total(totals["month"]) == Decimal("7.5")


def test_the_trend_has_30_utc_days_by_category(ledger: str) -> None:
    sql_name = sql(ledger, "SELECT current_database()")[0][0]
    sql(ledger, f"ALTER DATABASE \"{sql_name}\" SET timezone TO 'Asia/Kolkata'")
    try:
        event(ledger, "1", FIRST_DAY)
        event(ledger, "100", FIRST_DAY - SECOND)
        # Already the next day in India.
        event(ledger, "2", TODAY - SECOND, category="image")
        event(ledger, "3", TODAY - SECOND)
        trend = report(ledger).trend
    finally:
        sql(ledger, f'ALTER DATABASE "{sql_name}" RESET timezone')
    assert [day.day for day in trend] == [
        date(2026, 11, 3) + timedelta(days=n) for n in range(30)
    ]
    assert trend[0].total == 1
    assert (trend[-2].costs["image"], trend[-2].costs["llm"]) == (2, 3)
    assert trend[-1].total == 0
    assert sum(day.total for day in trend) == 6


def test_gauges_compare_costs_in_euros_with_every_cap(ledger: str) -> None:
    event(ledger, "1")
    event(ledger, "0.4", persona_id=OID, category="video")
    event(ledger, "3", MONDAY, category="image")
    event(ledger, "100", MONDAY - SECOND, category="image")
    gauges = {g.name: (g.spent_eur, g.cap_eur) for g in report(ledger).gauges}
    assert gauges == {
        "Everyone, today": (Decimal("0.7"), Decimal("1.5")),
        "Media, this week": (Decimal("1.7"), Decimal(5)),
        f"@{HANDLE}, today": (
            Decimal("0.5"),
            Decimal(str(OTHER_CHARACTER.core.daily_budget_eur)),
        ),
        "@other, today": (Decimal("0.2"), Decimal("0.5")),
    }


def test_gauges_show_what_the_guards_count(ledger: str) -> None:
    """Reservations included, as soon as they're made."""

    async def scenario(sessions: Sessions) -> None:
        costs = PostgresCostLedger(sessions)
        await costs.reserve(call("0.25", ts=NOW))
        await costs.reserve(call("0.5", category="video", ts=NOW))

    run_db(ledger, scenario)
    result = report(ledger)
    everyone, media = result.gauges[:2]
    assert (everyone.spent_eur, media.spent_eur) == (Decimal("0.375"), Decimal("0.25"))
    assert (result.unsettled, result.unsettled_cost) == (2, Decimal("0.75"))


# --- Tables ---


def run(run_id: str, outcome: str | None = None, **values: Any) -> dict[str, Any]:
    return {"workflow_id": f"wf-{run_id}", "run_id": run_id, "outcome": outcome} | (
        values
    )


def test_personas_cost_per_published_post_and_budget_share(ledger: str) -> None:
    for run_id, outcome in (
        ("a", "published"),
        ("a", "published"),
        ("b", "published"),
        ("c", "rejected"),
        ("d", None),
    ):
        event(ledger, "0.6", **run(run_id, outcome))
    event(ledger, "1.5", persona_id=OID)
    event(ledger, "9", persona_id=None)
    event(ledger, "100", FIRST_DAY - SECOND)

    deleted, mine, other = report(ledger).personas
    assert (mine.name, mine.total, mine.published) == (f"@{HANDLE}", 3, 2)
    assert mine.per_published == Decimal("1.5")
    budget = Decimal(str(OTHER_CHARACTER.core.daily_budget_eur))
    assert mine.budget_share == Decimal("1.5") / (budget * 30)
    assert (other.name, other.published, other.per_published) == ("@other", 0, None)
    assert other.budget_share == Decimal("0.05")  # EUR 0.75 of 30 x EUR 0.50
    assert (deleted.name, deleted.total) == ("(deleted persona)", 9)
    assert deleted.budget_share is None


def test_waste_is_the_cost_of_posts_that_were_not_published(ledger: str) -> None:
    for run_id, outcome, cost in (
        ("a", "published", "4"),
        ("b", "rejected", "1"),
        ("b", "rejected", "1"),
        ("c", "rejected", "0.5"),
        ("d", "failed", "0.25"),
        ("e", None, "50"),  # e.g. replies: not a post
    ):
        event(ledger, cost, **run(run_id, outcome))
    event(ledger, "100", FIRST_DAY - SECOND, **run("f", "dropped"))
    result = report(ledger)
    assert result.waste_share == Decimal("2.75") / Decimal("6.75")
    assert [(w.outcome, w.cost, w.runs) for w in result.waste] == [
        ("rejected", Decimal("2.5"), 2),
        ("dropped", Decimal(0), 0),
        ("failed", Decimal("0.25"), 1),
    ]
    assert (result.wasted, result.post_costs) == (Decimal("2.75"), Decimal("6.75"))


def test_waste_is_compared_with_the_30_days_before(ledger: str) -> None:
    assert report(ledger).previous_waste_share is None
    start = FIRST_DAY - timedelta(days=30)
    event(ledger, "1", start, **run("a", "dropped"))
    event(ledger, "3", FIRST_DAY - SECOND, **run("b", "published"))
    event(ledger, "50", FIRST_DAY - SECOND)  # not a post
    event(ledger, "100", start - SECOND, **run("c", "failed"))  # too old
    event(ledger, "100", FIRST_DAY, **run("d", "rejected"))  # in the current period
    event(ledger, "100", start, **run("e", "failed"), demo=True)
    assert report(ledger).previous_waste_share == Decimal("0.25")


def test_the_10_most_expensive_runs_with_their_costliest_trace(ledger: str) -> None:
    for n in range(11):
        event(ledger, str(n + 1), **run(f"run-{n:02}"))
    top = run("top", "published", persona_id=OID)
    event(ledger, "20", NOW - 2 * SECOND, **top, langfuse_trace_id="cheaper")
    event(ledger, "30", NOW - SECOND, **top, langfuse_trace_id="costliest")
    event(ledger, "40", **top)  # not traced
    event(ledger, "1000")  # not in a run
    # Another run of the same workflow id is a different run.
    event(ledger, "15", **(top | {"run_id": "again"}))

    runs = report(ledger).runs
    assert [r.run_id for r in runs[:3]] == ["top", "again", "run-10"]
    assert len(runs) == 10
    first = runs[0]
    assert (first.workflow_id, first.persona, first.outcome) == (
        "wf-top",
        "@other",
        "published",
    )
    assert (first.calls, first.total, first.started_at) == (3, 90, NOW - 2 * SECOND)
    assert first.trace_id == "costliest"
    assert runs[2].trace_id is None


def test_models_add_up_their_calls_units_and_mismatches(ledger: str) -> None:
    event(ledger, "1", units={"tokens_in": 100, "tokens_out": 20}, mismatch=True)
    event(ledger, "2", units={"tokens_in": 50})
    media: dict[str, Any] = {
        "provider": "acme",
        "model": "clips",
        "category": "video",
    }
    event(ledger, "5", units={"seconds": 5.5}, **media)
    result = report(ledger)
    video, llm = result.models
    assert (video.provider, video.model, video.category) == ("acme", "clips", "video")
    assert video.units == {"seconds": Decimal("5.5")}
    assert (llm.calls, llm.total, llm.mismatches) == (2, 3, 1)
    assert llm.units == {"tokens_in": 150, "tokens_out": 20}
    assert result.mismatches == 1


def test_an_empty_ledger_is_fine(db: str) -> None:
    result = report(db)
    assert total(result.totals["month"]) == sum(d.total for d in result.trend) == 0
    assert list(result.personas) == list(result.runs) == list(result.models) == []


# --- Export ---


def export(db: str, demo: bool = False) -> list[dict[str, str]]:
    async def scenario(sessions: Sessions) -> str:
        return await PostgresCostStore(sessions, CAPS).export(NOW, demo=demo)

    return list(csv.DictReader(io.StringIO(run_db(db, scenario))))


def test_the_export_has_every_event_of_the_30_days_oldest_first(ledger: str) -> None:
    newer = event(ledger, "0.25", units={"tokens_in": 7}, **run("a", "published"))
    older = event(ledger, "0.00001", FIRST_DAY, persona_id=None)
    event(ledger, "1", FIRST_DAY - SECOND)
    event(ledger, "1", demo=True)
    first, second = export(ledger)
    assert [first["id"], second["id"]] == [str(older), str(newer)]
    assert (first["cost_usd"], first["persona"]) == ("0.0000100000", "")
    assert (second["tokens_in"], second["persona"]) == ("7", HANDLE)
    assert (second["run_id"], second["outcome"]) == ("a", "published")


# --- Demo data ---


def test_demo_data_fills_the_page_and_never_mixes_with_real_costs(db: str) -> None:
    async def add(sessions: Sessions) -> tuple[int, int]:
        await seed(sessions, now=NOW)
        return await seed_costs(sessions, NOW), await seed_costs(sessions, NOW)

    first, second = run_db(db, add)
    assert first == second  # replaced, not added
    assert sql(db, "SELECT count(*), bool_and(demo) FROM agent.cost_events") == [
        (first, True)
    ]
    real = event(db, "0.01", persona_id=None)

    demo = report(db, demo=True)
    assert all(day.total > 0 for day in demo.trend)
    assert all(total > 0 for total in demo.totals["month"].values())
    assert len(demo.runs) == 10 and len(demo.personas) == 3
    assert all(w.cost > 0 for w in demo.waste)
    assert demo.mismatches > 0
    assert all(p.published for p in demo.personas)
    assert str(real) not in {row["id"] for row in export(db, demo=True)}

    result = report(db)
    assert total(result.totals["month"]) == Decimal("0.01")
    assert result.gauges[0].spent_eur == Decimal("0.005")
    assert [row["id"] for row in export(db)] == [str(real)]

    run_db(db, clear)
    assert sql(db, "SELECT id FROM agent.cost_events") == [(real,)]


# --- Pipelines before and after ---


def submitted(db: str, name: str, *calls: tuple[str, str], **values: Any) -> None:
    """A run with these (step, cost) calls, in order, whose post was submitted."""
    ids = run(name)
    persona = values.pop("persona_id", PID)
    start = values.pop("start", NOW - timedelta(hours=1))
    for number, (step, cost) in enumerate(calls):
        ts = start + timedelta(minutes=number)
        event(db, cost, ts, **ids, step=step, persona_id=persona, **values)
    sql(
        db,
        "INSERT INTO platform.posts (id, persona_id, format, topic, caption, "
        "media_uri, status, workflow_id, workflow_run_id) "
        "VALUES (%s, %s, 'video', 't', 'c', %s, 'pending_review', %s, %s)",
        uuid4(),
        persona,
        f"fake://media/{name}",
        ids["workflow_id"],
        ids["run_id"],
    )


BEFORE = (("Plan", "1"), ("Critique", "2"), ("Plan", "4"), ("Critique", "8"))
AFTER = (("Plan", "0.5"), ("DraftText", "1"), ("DraftText", "1"), ("TextCritique", "2"))


def test_the_latest_submitted_post_of_each_pipeline_is_compared(ledger: str) -> None:
    long_ago = NOW - timedelta(days=90)  # over all time, unlike the rest of the page
    submitted(ledger, "older", ("Critique", "99"), start=long_ago - timedelta(days=1))
    submitted(ledger, "before", *BEFORE, start=long_ago)
    submitted(ledger, "after", *AFTER)
    [comparison] = report(ledger).comparisons
    assert comparison.persona == f"@{HANDLE}"
    before, after = comparison.before, comparison.after
    assert (before.workflow_id, before.calls, before.cost) == ("wf-before", 4, 15)
    assert before.rework == 3  # the first Plan and the first Critique
    assert (after.workflow_id, after.calls, after.format) == ("wf-after", 4, "video")
    assert (after.cost, after.rework) == (Decimal("4.5"), 1)
    assert comparison.change == Decimal("-0.7")


def test_only_comparable_posts_are_compared(ledger: str) -> None:
    submitted(ledger, "before", *BEFORE)
    submitted(ledger, "other", *AFTER, persona_id=OID)  # another persona
    submitted(ledger, "demo", *AFTER, demo=True)
    for step, cost in AFTER:  # never submitted
        event(ledger, cost, **run("dropped"), step=step)
    assert report(ledger).comparisons == []


def test_media_and_embeddings_never_count_as_rework(ledger: str) -> None:
    submitted(ledger, "before", *BEFORE)
    submitted(ledger, "after", *AFTER)
    ids = run("after")
    for _ in range(2):
        event(ledger, "50", **ids, step="Generate", category="video")
        event(ledger, "0.25", **ids, step="Embed", category="embedding")
    [comparison] = report(ledger).comparisons
    assert comparison.after.calls == 6
    assert (comparison.after.cost, comparison.after.rework) == (5, 1)


# --- Spawns have their own pool ---


def test_the_page_leaves_spawns_out_and_has_a_pool_of_its_own(ledger: str) -> None:
    sid = uuid4()
    event(ledger, "2")  # an agent's
    event(ledger, "3.5", persona_id=None, spawn_id=sid, category="video")
    event(ledger, "0.5", persona_id=None, spawn_id=sid, settled_at=None)
    event(ledger, "1", DECEMBER, persona_id=None, spawn_id=uuid4())
    made = report(ledger)
    assert total(made.totals["today"]) == Decimal(2)  # the agents' side only
    assert [g.spent_eur for g in made.gauges[:2]] == [Decimal("1.0"), Decimal(0)]
    assert made.unsettled == 0  # the unsettled spawn call is the pool's
    spawn = made.spawn
    assert spawn is not None
    assert (spawn.today, spawn.week) == (Decimal(4), Decimal(5))
    assert spawn.month == Decimal(5) and spawn.unsettled == 1
    assert spawn.gauge.name == "Spawns, today"
    assert spawn.gauge.spent_eur == Decimal(4) * Decimal("0.5")
    assert spawn.gauge.cap_eur == Decimal(30) * Decimal("0.5")
    assert [(line.spawn_id, line.calls, line.cost) for line in spawn.spawns[:1]] == [
        (sid, 2, Decimal(4))
    ]
