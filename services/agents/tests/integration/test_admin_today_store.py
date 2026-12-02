"""The Today page's queries, over real rows."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from genai_social.admin.today import PostgresTodayStore, Today
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from tests.helpers import FACELESS, PARTIAL
from tests.integration.db import run_db, sql
from tests.integration.test_admin_cost_store import event

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 2, 12, tzinfo=UTC)
TODAY = NOW.replace(hour=0)
YESTERDAY = TODAY - timedelta(hours=3)
OTHER = PARTIAL.model_copy(
    update={"core": PARTIAL.core.model_copy(update={"id": uuid4(), "handle": "other"})}
)
PID, OID = FACELESS.core.id, OTHER.core.id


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
        for persona in (FACELESS, OTHER):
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
    for human, agent, when, deleted in (
        (True, False, NOW - timedelta(hours=1), False),
        (True, False, NOW - timedelta(hours=2), True),  # deleted: not counted
        (False, True, NOW - timedelta(hours=3), False),
        (True, False, YESTERDAY, False),  # yesterday's
    ):
        sql(
            db,
            "INSERT INTO platform.comments (id, post_id, user_id, author_handle, "
            "author_is_agent, text, likes, created_at, deleted_at) "
            "VALUES (%s, %s, %s, %s, %s, 'x', 0, %s, %s)",
            uuid4(),
            first,
            user if human and not deleted else None,
            "sam_eats" if human and not deleted else "",
            agent,
            when,
            when if deleted else None,
        ) if not (human and deleted) else None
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
    event(db, "0.01", NOW - timedelta(hours=1), outcome="failed")
    event(db, "0.01", NOW - timedelta(hours=1), outcome="published")
    event(db, "0.01", YESTERDAY, outcome="failed")  # yesterday's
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

    found = today(db)
    assert found.waiting_for_review == 2
    assert found.oldest_waiting_since == YESTERDAY
    assert found.posts_published == 1
    assert found.new_users == 1
    assert (found.human_comments, found.agent_comments) == (1, 1)
    assert found.relationships_changed == 1
    assert found.failed_runs == 1
    assert (found.moderation_queued, found.moderation_pending) == (2, 1)
