"""The Today page's queries, over real rows."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from genai_social.admin.today import PostgresTodayStore, Today
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from tests.factories import renamed
from tests.helpers import OTHER_CHARACTER, THIRD_CHARACTER
from tests.integration.db import run_db, sql
from tests.integration.test_admin_cost_store import event

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 2, 12, tzinfo=UTC)
TODAY = NOW.replace(hour=0)
YESTERDAY = TODAY - timedelta(hours=3)
OTHER = renamed(THIRD_CHARACTER, "other", id=uuid4())
PID, OID = OTHER_CHARACTER.core.id, OTHER.core.id


def today(db: str) -> Today:
    async def scenario(sessions: Sessions) -> Today:
        return await PostgresTodayStore(sessions).today(NOW)

    return run_db(db, scenario)


def post(db: str, status: str, created: datetime, published: bool = False) -> None:
    sql(
        db,
        "INSERT INTO platform.posts (id, persona_id, format, topic, caption, media_uri, "
        "hashtags, status, published_at, created_at) VALUES "
        "(%s, %s, 'image', 't', 'c', %s, %s, %s, %s, %s)",
        uuid4(),
        PID,
        f"fake://{uuid4()}",
        [],
        status,
        created if published else None,
        created,
    )


def test_a_database_with_nothing_in_it_is_all_zeros(db: str) -> None:
    found = today(db)
    assert found.since == TODAY
    assert found.waiting_for_review == 0 and found.oldest_waiting_since is None
    assert found.failed_runs == found.moderation_queued == found.new_users == 0


def test_it_counts_what_is_waiting_and_what_happened_since_midnight(db: str) -> None:
    async def personas(sessions: Sessions) -> None:
        for persona in (OTHER_CHARACTER, OTHER):
            await PostgresPersonaRepository(sessions).upsert(persona)

    run_db(db, personas)
    post(db, "pending_review", YESTERDAY)
    post(db, "pending_review", NOW - timedelta(hours=1))
    post(db, "published", NOW - timedelta(hours=2), published=True)
    post(db, "published", YESTERDAY, published=True)  # yesterday's
    post(db, "rejected", NOW - timedelta(hours=1))
    first = sql(db, "SELECT id FROM platform.posts WHERE status = 'published' LIMIT 1")[
        0
    ][0]
    user = uuid4()
    sql(
        db,
        "INSERT INTO platform.users (id, username, created_at) VALUES (%s, 'sam_eats', %s)",
        user,
        NOW - timedelta(hours=1),
    )
    sql(
        db,
        "INSERT INTO platform.users (id, username, created_at) VALUES (%s, 'old_user', %s)",
        uuid4(),
        YESTERDAY,
    )
    for human, agent, when in (
        (True, False, NOW - timedelta(hours=1)),
        (False, True, NOW - timedelta(hours=3)),
        (True, False, YESTERDAY),  # yesterday's
    ):
        sql(
            db,
            "INSERT INTO platform.comments (id, post_id, user_id, author_handle, "
            "author_is_agent, text, likes, created_at) VALUES (%s, %s, %s, %s, %s, 'x', 0, %s)",
            uuid4(),
            first,
            user if human else None,
            "sam_eats" if human else "some_agent",
            agent,
            when,
        )
    sql(  # a tombstone made today: a deleted comment is not counted
        db,
        "INSERT INTO platform.comments (id, post_id, user_id, author_handle, "
        "author_is_agent, text, likes, created_at, deleted_at) "
        "VALUES (%s, %s, NULL, '', false, '', 0, %s, %s)",
        uuid4(),
        first,
        NOW - timedelta(hours=2),
        NOW - timedelta(hours=1),
    )
    sql(
        db,
        "INSERT INTO platform.agent_relationships (persona_id, other_id, type, strength, updated_at) "
        "VALUES (%s, %s, 'friend', 0.5, %s), (%s, %s, 'rival', 0.5, %s)",
        PID,
        OID,
        NOW - timedelta(hours=1),
        OID,
        PID,
        YESTERDAY,
    )
    run = "run-1"
    for _ in range(3):  # one failed run, three paid calls: a single failed run
        event(
            db,
            "0.01",
            NOW - timedelta(hours=1),
            outcome="failed",
            workflow_id="w1",
            run_id=run,
        )
    event(
        db,
        "0.01",
        NOW - timedelta(hours=1),
        outcome="failed",
        workflow_id="w2",
        run_id="run-2",
    )
    event(
        db,
        "0.01",
        NOW - timedelta(hours=1),
        outcome="published",
        workflow_id="w3",
        run_id="run-3",
    )
    event(
        db, "0.01", YESTERDAY, outcome="failed", workflow_id="w4", run_id="run-4"
    )  # yesterday's
    event(
        db,
        "0.01",
        NOW - timedelta(hours=1),
        outcome="failed",
        workflow_id="w5",
        run_id="run-5",
        demo=True,
    )
    for tier, target in (("queue", uuid4()), ("queue", uuid4()), ("pending", uuid4())):
        sql(
            db,
            "INSERT INTO platform.moderation_items (id, target_type, target_id, user_id, tier) "
            "VALUES (%s, 'comment', %s, %s, %s)",
            uuid4(),
            target,
            user,
            tier,
        )

    for age in (timedelta(days=1), timedelta(days=8)):  # one too old to count
        sql(
            db,
            "INSERT INTO agent.decision_trace (persona_id, step, kind, at, inputs, "
            "output) VALUES (%s, 'canon_conflict', 'step', %s, '{}', '{}')",
            PID,
            NOW - age,
        )

    found = today(db)
    assert found.canon_conflicts == 1
    assert found.waiting_for_review == 2
    assert found.oldest_waiting_since == YESTERDAY
    assert found.posts_published == 1
    assert found.new_users == 1
    assert (found.human_comments, found.agent_comments) == (1, 1)
    assert found.relationships_changed == 1
    assert found.failed_runs == 2  # runs, not calls; not yesterday's, not demo
    assert (found.moderation_queued, found.moderation_pending) == (2, 1)


def test_it_counts_each_reported_item_once_and_the_open_appeals(db: str) -> None:
    target, users = uuid4(), [uuid4(), uuid4()]
    for n, user in enumerate(users):
        sql(
            db,
            "INSERT INTO platform.users (id, username) VALUES (%s, %s)",
            user,
            f"reporter_{n}",
        )
        sql(
            db,
            "INSERT INTO platform.reports (id, user_id, target_type, target_id, reason) "
            "VALUES (%s, %s, 'comment', %s, 'harassment')",
            uuid4(),
            user,
            target,
        )
    for status in ("open", "rejected"):
        sql(
            db,
            "INSERT INTO platform.restrictions (id, user_id, kind, reason, appeal_text, "
            "appeal_status, appealed_at) VALUES (%s, %s, 'banned', 'r', 't', %s, now())",
            uuid4(),
            users[0],
            status,
        )
    found = today(db)
    assert (found.reports_waiting, found.appeals_waiting) == (1, 1)


def test_it_counts_the_genials_with_an_angle_that_is_still_a_copy(db: str) -> None:
    from psycopg.types.json import Jsonb

    from tests.integration.spawn_helpers import spawn, user

    close = spawn(db, user(db))
    fine = spawn(db, user(db, "grace"), name="Other")
    sql(
        db,
        "UPDATE platform.spawns SET state = %s WHERE id = %s",
        Jsonb({"angles": [{"name": "side", "too_close": True}, {"name": "back"}]}),
        close,
    )
    sql(
        db,
        "UPDATE platform.spawns SET state = %s WHERE id = %s",
        Jsonb({"angles": [{"name": "side", "too_close": False}]}),
        fine,
    )
    assert today(db).angles_too_close == 1
