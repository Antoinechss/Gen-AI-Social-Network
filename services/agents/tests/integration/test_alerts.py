"""The alert sweep on Postgres: each failure is told once, the first sweep tells nothing, old news
is never told, a message that could not be delivered is tried again, and the digest is daily
(docs/decisions/0049). Nothing is sent anywhere: the notifier is a fake."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from genai_social.alerts.ntfy import Priority
from genai_social.alerts.sweep import AlertSweep
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.generation.config import load_monitor_config
from genai_social.generation.jobs import PostgresGenerationStore
from tests.helpers import OTHER_CHARACTER
from tests.integration.db import run_db, sql
from tests.integration.spawn_helpers import spawn, user

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 16, 9, 0, tzinfo=UTC)
CONFIG = load_monitor_config()
PID = OTHER_CHARACTER.core.id


class FakeNotifier:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str | None, str]] = []
        self.up = True

    async def send(
        self,
        title: str,
        message: str,
        *,
        link: str | None = None,
        priority: Priority = "default",
        tags: tuple[str, ...] = (),
    ) -> bool:
        if not self.up:
            return False
        self.sent.append((title, message, link, priority))
        return True


def sweep(
    sessions: Sessions, notifier: FakeNotifier, *, digest: bool = False
) -> AlertSweep:
    return AlertSweep(
        sessions=sessions,
        notifier=notifier,
        generation=PostgresGenerationStore(sessions),
        admin_url="http://admin.test:8400/",
        digest=digest,
    )


def job(
    db: str,
    status: str,
    *,
    kind: str = "video",
    at: datetime = NOW,
    error: str | None = None,
) -> UUID:
    call = uuid4()
    sql(
        db,
        "INSERT INTO agent.media_jobs (call_id, key, persona_id, provider, model, kind, started_at, "
        "status, error) VALUES (%s, %s, %s, 'fal', 'kling', %s, %s, %s, %s)",
        call, f"post/{call}", PID, kind, at, status, error,
    )  # fmt: skip
    return call


def test_each_failure_is_told_once_after_a_silent_first_sweep(db: str) -> None:
    notifier = FakeNotifier()

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        job(
            db, "failed", at=NOW - timedelta(minutes=30), error="403 forbidden"
        )  # before the baseline
        s = sweep(sessions, notifier)
        assert (
            await s.run(NOW) == 0 and notifier.sent == []
        )  # the baseline: no old news
        assert sql(
            db, "SELECT count(*) FROM agent.alerts_sent WHERE key = 'baseline'"
        ) == [(1,)]
        # A new failure, then one sweep: told, with a link; the next sweep: not again.
        job(db, "failed", at=NOW + timedelta(minutes=1), error="429 too many requests")
        later = NOW + timedelta(minutes=2)
        assert await sweep(sessions, notifier).run(later) == 1
        [(title, message, link, priority)] = notifier.sent
        assert (
            title.startswith("Failed: ")
            and "limiting" in message
            and priority == "high"
        )
        assert link == "http://admin.test:8400/generation"
        assert "429" not in message  # never the provider's own text
        assert await sweep(sessions, notifier).run(later + timedelta(minutes=2)) == 0
        assert len(notifier.sent) == 1

    run_db(db, scenario)


def test_a_job_is_stuck_after_its_expected_time_and_told_once(db: str) -> None:
    notifier = FakeNotifier()

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        assert await sweep(sessions, notifier).run(NOW) == 0  # baseline
        job(
            db,
            "sent",
            kind="video",
            at=NOW - timedelta(seconds=CONFIG.expected_s.video - 120),
        )
        assert (
            await sweep(sessions, notifier).run(NOW + timedelta(minutes=1)) == 0
        )  # not yet
        late = NOW + timedelta(minutes=10)
        assert await sweep(sessions, notifier).run(late) == 1
        assert (
            notifier.sent[0][0].startswith("Stuck: ")
            and "expected" in notifier.sent[0][1]
        )
        assert await sweep(sessions, notifier).run(late + timedelta(minutes=5)) == 0

    run_db(db, scenario)


def test_spawns_that_fail_intros_that_cannot_be_made_and_failed_runs_are_told(
    db: str,
) -> None:
    notifier = FakeNotifier()
    owner = user(db)
    failed = spawn(db, owner, name="Mochi")
    sql(db, "UPDATE platform.spawns SET status = 'failed', failure_reason = 'looks_failed', "
        "expires_at = NULL, queued_phase = NULL, ticket = 'refunded', updated_at = %s WHERE id = %s",
        NOW + timedelta(minutes=1), failed)  # fmt: skip

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        # The baseline would swallow these: take it first, then they happen.
        sql(
            db,
            "UPDATE platform.spawns SET updated_at = %s WHERE id = %s",
            NOW - timedelta(hours=5),
            failed,
        )
        assert await sweep(sessions, notifier).run(NOW) == 0
        sql(
            db,
            "UPDATE platform.spawns SET updated_at = %s WHERE id = %s",
            NOW + timedelta(minutes=1),
            failed,
        )
        sql(
            db,
            "INSERT INTO agent.cost_events (id, ts, category, provider, model, step, persona_id, run_id, "
            "cost_usd, outcome, demo, workflow_id) VALUES (%s, %s, 'llm', 'x', 'm', 'Plan', %s, 'run-1', "
            "0.01, 'failed', false, 'wf')",
            uuid4(), NOW + timedelta(minutes=1), PID,
        )  # fmt: skip
        assert await sweep(sessions, notifier).run(NOW + timedelta(minutes=2)) == 2

    run_db(db, scenario)
    titles = sorted(t for t, *_ in notifier.sent)
    assert titles == ["A post failed", "A spawn failed"]
    spawn_message = next(m for t, m, *_ in notifier.sent if t == "A spawn failed")
    assert (
        "Mochi" in spawn_message
        and "none of the looks passed the check" in spawn_message
    )


def test_a_message_that_could_not_be_delivered_is_tried_again_and_a_flood_is_summed_up(
    db: str,
) -> None:
    notifier = FakeNotifier()

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        assert await sweep(sessions, notifier).run(NOW) == 0
        job(db, "failed", at=NOW + timedelta(minutes=1), error="500 internal")
        notifier.up = False
        assert (
            await sweep(sessions, notifier).run(NOW + timedelta(minutes=2)) == 0
        )  # not delivered
        notifier.up = True
        assert (
            await sweep(sessions, notifier).run(NOW + timedelta(minutes=4)) == 1
        )  # told now
        assert await sweep(sessions, notifier).run(NOW + timedelta(minutes=6)) == 0
        # Eight failures at once: five are told, then one message for the rest.
        for n in range(8):
            job(db, "failed", at=NOW + timedelta(minutes=7, seconds=n), error="500")
        before = len(notifier.sent)
        await sweep(sessions, notifier).run(NOW + timedelta(minutes=9))
        assert len(notifier.sent) - before == CONFIG.alerts.max_per_sweep + 1
        assert notifier.sent[-1][0] == "3 more alert(s)"
        assert await sweep(sessions, notifier).run(NOW + timedelta(minutes=11)) == 0

    run_db(db, scenario)


def test_a_failure_older_than_the_lookback_is_never_told(db: str) -> None:
    notifier = FakeNotifier()

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        assert await sweep(sessions, notifier).run(NOW) == 0
        job(
            db,
            "failed",
            at=NOW - timedelta(hours=CONFIG.alerts.lookback_hours + 1),
            error="500",
        )
        assert await sweep(sessions, notifier).run(NOW + timedelta(minutes=2)) == 0

    run_db(db, scenario)
    assert notifier.sent == []


def test_the_digest_goes_out_once_a_day_from_its_hour_and_only_when_asked(
    db: str,
) -> None:
    notifier, quiet = FakeNotifier(), FakeNotifier()

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        early = NOW.replace(hour=CONFIG.alerts.digest_hour_utc - 1)
        assert await sweep(sessions, notifier, digest=True).run(early) == 0  # baseline
        job(db, "stored", at=early + timedelta(minutes=1))
        job(db, "failed", at=early + timedelta(minutes=2), error="500")
        assert (
            await sweep(sessions, notifier, digest=True).run(
                early + timedelta(minutes=3)
            )
            == 1
        )  # the failure
        notifier.sent.clear()
        morning = NOW.replace(hour=CONFIG.alerts.digest_hour_utc, minute=5)
        await sweep(sessions, notifier, digest=True).run(morning)
        [(title, message, link, _)] = notifier.sent
        assert (
            title == "Genials: the last 24 hours"
            and "1 paid job(s) done, 1 failed" in message
        )
        assert link == "http://admin.test:8400/generation"
        await sweep(sessions, notifier, digest=True).run(morning + timedelta(minutes=5))
        assert len(notifier.sent) == 1  # once a day
        await sweep(sessions, quiet, digest=False).run(morning + timedelta(days=1))
        assert quiet.sent == []  # off unless asked

    run_db(db, scenario)


def test_the_first_sweep_records_every_kind_of_problem_and_tells_none(db: str) -> None:
    """Whatever is wrong when alerts are first turned on is on the Generation page, not on the
    phone: a failed job, a stuck job, a failed spawn, an intro that could not be made, a failed
    run. The second sweep tells nothing either; the next new failure is told."""
    notifier = FakeNotifier()
    owner = user(db)
    failed = spawn(
        db,
        owner,
        name="Mochi",
        status="failed",
        failure_reason="provider_error",
        queued_phase=None,
    )
    waiting = spawn(
        db,
        owner,
        name="Elias",
        status="spawned",
        intro_status="pending",
        queued_phase=None,
    )

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        sql(db, "UPDATE platform.spawns SET updated_at = %s WHERE id = %s",
            NOW - timedelta(minutes=20), failed)  # fmt: skip
        sql(db, "UPDATE platform.spawns SET persona_id = %s, updated_at = %s WHERE id = %s",
            PID, NOW - timedelta(minutes=20), waiting)  # fmt: skip
        job(db, "failed", at=NOW - timedelta(minutes=30), error="403 forbidden")
        became_stuck = NOW - timedelta(minutes=10)
        job(
            db,
            "sent",
            kind="video",
            at=became_stuck - timedelta(seconds=CONFIG.expected_s.video),
        )
        sql(db, "INSERT INTO agent.cost_events (id, ts, category, provider, model, step, persona_id, "
            "run_id, cost_usd, outcome, demo, workflow_id) VALUES (%s, %s, 'llm', 'x', 'm', 'Plan', %s, "
            "'run-old', 0.01, 'failed', false, 'wf')", uuid4(), NOW - timedelta(minutes=15), PID)  # fmt: skip
        assert await sweep(sessions, notifier).run(NOW) == 0
        assert notifier.sent == []
        keys = {str(k) for (k,) in sql(db, "SELECT key FROM agent.alerts_sent")}
        assert {"baseline"} < keys
        assert {k.split(":")[0] for k in keys} >= {
            "job",
            "stuck",
            "spawn",
            "intro",
            "run",
            "baseline",
        }
        # The next sweep: still nothing, though every one of them is still there.
        assert await sweep(sessions, notifier).run(NOW + timedelta(minutes=2)) == 0
        job(db, "failed", at=NOW + timedelta(minutes=3), error="500")
        assert await sweep(sessions, notifier).run(NOW + timedelta(minutes=4)) == 1

    run_db(db, scenario)


def test_a_job_that_has_been_stuck_for_hours_is_never_told(db: str) -> None:
    """The old `create-voice` row: stuck for 345 minutes when alerts came on. It is on the
    Generation page; it is not an alert, whether or not the baseline had caught it."""
    notifier = FakeNotifier()

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        assert await sweep(sessions, notifier).run(NOW) == 0  # the baseline
        job(db, "sent", kind="video", at=NOW - timedelta(hours=6))
        job(db, "sent", kind="image", at=NOW - timedelta(hours=5))
        assert await sweep(sessions, notifier).run(NOW + timedelta(minutes=2)) == 0
        # One that became stuck a few minutes ago is told, once.
        job(
            db,
            "sent",
            kind="video",
            at=NOW - timedelta(seconds=CONFIG.expected_s.video + 120),
        )
        assert await sweep(sessions, notifier).run(NOW + timedelta(minutes=4)) == 1
        assert notifier.sent[0][0].startswith("Stuck: ")

    run_db(db, scenario)


def test_a_voice_row_left_generated_never_shows_up_as_stuck(db: str) -> None:
    notifier = FakeNotifier()

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        assert await sweep(sessions, notifier).run(NOW) == 0
        job(
            db,
            "generated",
            kind="voice",
            at=NOW - timedelta(seconds=CONFIG.expected_s.voice + 60),
        )
        assert await sweep(sessions, notifier).run(NOW + timedelta(minutes=2)) == 0

    run_db(db, scenario)
    assert notifier.sent == []


def waiting_post(
    db: str, at: datetime, *, fmt: str = "image", intro: bool = False
) -> str:
    media = f"media://{uuid4()}.png"
    sql(
        db,
        "INSERT INTO platform.posts (id, persona_id, format, topic, caption, media_uri, hashtags, "
        "status, published_at, created_at, is_intro) VALUES (%s, %s, %s, 't', "
        "'a caption nobody may read', %s, %s, 'pending_review', NULL, %s, %s)",
        uuid4(), PID, fmt, media, [], at, intro,
    )  # fmt: skip
    return media


def test_a_post_and_an_intro_entering_the_review_queue_are_told_once(db: str) -> None:
    notifier = FakeNotifier()

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        waiting_post(db, NOW - timedelta(minutes=10))  # before the baseline
        assert await sweep(sessions, notifier).run(NOW) == 0
        waiting_post(db, NOW + timedelta(minutes=1), fmt="video")
        waiting_post(db, NOW + timedelta(minutes=1), fmt="video", intro=True)
        assert await sweep(sessions, notifier).run(NOW + timedelta(minutes=2)) == 2
        assert await sweep(sessions, notifier).run(NOW + timedelta(minutes=4)) == 0

    run_db(db, scenario)
    handle = OTHER_CHARACTER.core.handle
    assert sorted(notifier.sent) == [
        (f"To review: @{handle}", "intro · 3 waiting in total", None, "default"),
        (f"To review: @{handle}", "video · 3 waiting in total", None, "default"),
    ]
    assert not any("caption" in message for _, message, *_ in notifier.sent)


def test_review_alerts_are_off_with_their_setting_and_counted_in_the_digest(
    db: str,
) -> None:
    notifier = FakeNotifier()

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        assert await sweep(sessions, notifier).run(NOW) == 0
        waiting_post(db, NOW + timedelta(minutes=1))
        quiet = AlertSweep(
            sessions=sessions, notifier=notifier,
            generation=PostgresGenerationStore(sessions), review=False,
        )  # fmt: skip
        assert await quiet.run(NOW + timedelta(minutes=2)) == 0
        morning = NOW.replace(hour=CONFIG.alerts.digest_hour_utc) + timedelta(days=1)
        await sweep(sessions, notifier, digest=True).run(morning)

    run_db(db, scenario)
    [(title, message, _link, _priority)] = notifier.sent[-1:]
    assert title == "Genials: the last 24 hours" and "1 waiting for review." in message


def test_at_most_max_per_sweep_review_alerts_go_out(db: str) -> None:
    notifier = FakeNotifier()

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        assert await sweep(sessions, notifier).run(NOW) == 0
        for _ in range(CONFIG.alerts.max_per_sweep + 2):
            waiting_post(db, NOW + timedelta(minutes=1))
        await sweep(sessions, notifier).run(NOW + timedelta(minutes=2))

    run_db(db, scenario)
    assert len(notifier.sent) == CONFIG.alerts.max_per_sweep + 1  # then "2 more"
    assert notifier.sent[-1][0] == "2 more alert(s)"
