"""Three dropped posts in a row stop a genial's posts, and the owner is told (ADR 0043)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from genai_social.alerts.sweep import AlertSweep
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.post_stops import PostgresPostStops
from genai_social.generation.jobs import PostgresGenerationStore
from genai_social.posting import run as posting_command
from tests.helpers import OTHER_CHARACTER
from tests.integration.db import run_db, sql

PID = OTHER_CHARACTER.core.id
HANDLE = OTHER_CHARACTER.core.handle
NOW = datetime(2026, 12, 17, 12, tzinfo=UTC)


def a_run(db: str, outcome: str | None, minutes: int, kind: str = "post") -> str:
    """One finished run of the genial's, as the cost ledger keeps it: two paid calls."""
    run_id = str(uuid4())
    for call in range(2):
        sql(
            db,
            "INSERT INTO agent.cost_events (id, ts, category, provider, model, persona_id, "
            "workflow_id, run_id, step, cost_usd, outcome) VALUES "
            "(%s, %s, 'llm', 'anthropic', 'm', %s, %s, %s, 'Plan', 0.01, %s)",
            uuid4(),
            NOW + timedelta(minutes=minutes, seconds=call),
            PID,
            f"{kind}-{HANDLE}",
            run_id,
            outcome,
        )
    return run_id


def test_the_third_drop_in_a_row_stops_the_posts_once_and_resume_starts_over(
    db: str,
) -> None:
    lines: list[str] = []

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        stops = PostgresPostStops(sessions)
        for minutes in (1, 2):
            run = a_run(db, "dropped", minutes)
            assert not await stops.after_drop(run, NOW)  # two is not enough
        a_run(db, "dropped", 3, kind="engage")  # not a post: it does not count
        third = a_run(db, "dropped", 4)
        assert not await stops.is_stopped(PID)
        assert await stops.after_drop(third, NOW + timedelta(minutes=5))
        assert await stops.is_stopped(PID)
        assert not await stops.after_drop(third, NOW)  # once, not again
        assert [(p, h) for p, h, _ in await stops.stopped()] == [(PID, HANDLE)]
        # The owner is told (the sweep sends each key once).
        sweep = AlertSweep(
            sessions=sessions,
            notifier=None,  # type: ignore[arg-type]
            generation=PostgresGenerationStore(sessions),
        )
        later = NOW + timedelta(minutes=6)
        alerts = await sweep._events(later, later - timedelta(hours=2))
        [alert] = [a for a in alerts if a.title == "Posts stopped"]
        assert f"@{HANDLE}: 3 posts in a row" in alert.message
        assert f"genai_social.posting resume {HANDLE}" in alert.message
        assert alert.key.startswith(f"posts:{PID}:")

        async def command(*argv: str) -> int:
            return await posting_command(
                stops, argv, lines.append, lambda: NOW + timedelta(minutes=10)
            )

        assert await command("status") == 0
        assert f"@{HANDLE}: posts stopped since" in "\n".join(lines)
        assert await command("resume", "nobody") == 1
        assert await command("resume", f"@{HANDLE}") == 0
        assert not await stops.is_stopped(PID)
        # The old drops are not counted again: one more is only the first.
        again = a_run(db, "dropped", 20)
        assert not await stops.after_drop(again, NOW)

    run_db(db, scenario)


def test_a_post_that_went_through_breaks_the_row(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        stops = PostgresPostStops(sessions)
        for minutes, outcome in enumerate(
            ("dropped", "published", "dropped", "dropped"), start=1
        ):
            run = a_run(db, outcome, minutes)
        assert not await stops.after_drop(run, NOW)
        a_run(db, None, 9)  # a run still going is not counted
        last = a_run(db, "dropped", 10)
        assert await stops.after_drop(last, NOW)

    run_db(db, scenario)
