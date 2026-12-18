"""The Engine page's queries, over real rows."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from genai_social.admin.engine import DAYS, Engine, PostgresEngineStore
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from tests.helpers import OTHER_CHARACTER
from tests.integration.db import run_db, sql
from tests.integration.test_admin_cost_store import event

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)
PID = OTHER_CHARACTER.core.id
ago = lambda **d: NOW - timedelta(**d)


def engine(db: str) -> Engine:
    async def scenario(sessions: Sessions) -> Engine:
        return await PostgresEngineStore(sessions).engine(NOW)

    return run_db(db, scenario)


def seed(db: str) -> None:
    async def personas(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)

    run_db(db, personas)


def post(
    db: str, status: str, when: datetime, reason: str | None = None, intro: bool = False
) -> None:
    sql(
        db,
        "INSERT INTO platform.posts (id, persona_id, format, topic, caption, media_uri, hashtags, "
        "status, is_intro, rejection_reason, published_at, created_at) "
        "VALUES (%s, %s, 'image', 't', 'c', %s, %s, %s, %s, %s, %s, %s)",
        uuid4(),
        PID,
        f"fake://{uuid4()}",
        [],
        status,
        intro,
        reason,
        when if status == "published" else None,
        when,
    )


def test_a_genial_with_nothing_has_zeros_and_no_cost_per_post(db: str) -> None:
    seed(db)
    found = engine(db)
    assert len(found.days) == DAYS and found.days[-1].day == NOW.date()
    only = found.genials[0]
    assert only.published == only.dropped == only.replies == only.nudges == 0
    assert only.cost_usd == 0 and only.cost_per_post is None and only.reasons == ()


def test_it_counts_posts_runs_replies_nudges_and_story_and_says_why(db: str) -> None:
    seed(db)
    post(db, "published", ago(days=1))
    post(db, "published", ago(days=2))
    post(db, "published", ago(days=1), intro=True)  # an intro is not a post
    post(db, "published", ago(days=40))  # outside the window
    post(db, "rejected", ago(days=1), reason="off brand")
    post(db, "rejected", ago(days=2), reason="off brand")
    event(db, "1.00", ago(hours=3), outcome="published", workflow_id="w1", run_id="r1")
    event(db, "0.50", ago(hours=3), outcome="dropped", workflow_id="w2", run_id="r2")
    event(db, "0.25", ago(hours=3), outcome="dropped", workflow_id="w3", run_id="r3")
    event(db, "0.25", ago(hours=3), outcome="failed", workflow_id="w4", run_id="r4")
    event(
        db,
        "9.00",
        ago(hours=3),
        outcome="published",
        workflow_id="w5",
        run_id="r5",
        demo=True,
    )
    sql(
        db,
        "INSERT INTO agent.post_run_reasons (run_id, persona_id, outcome, reason, created_at) VALUES "
        "('r2', %s, 'dropped', 'no page could be fetched', %s), ('r3', %s, 'dropped', 'no page could be fetched', %s)",
        PID,
        ago(hours=3),
        PID,
        ago(hours=3),
    )
    user = uuid4()
    sql(db, "INSERT INTO platform.users (id, username) VALUES (%s, 'sam_eats')", user)
    for taken in (True, False):
        sql(
            db,
            "INSERT INTO platform.genial_nudges (id, persona_id, user_id, text, created_at, used_at) "
            "VALUES (%s, %s, %s, 'try pasta', %s, %s)",
            uuid4(),
            PID,
            user,
            ago(days=1),
            ago(hours=1) if taken else None,
        )
    sql(
        db,
        "INSERT INTO agent.replies (reply_id, persona_id, comment_id, post_id, text, created_at) "
        "VALUES (%s, %s, %s, %s, 'thanks', %s)",
        uuid4(),
        PID,
        uuid4(),
        uuid4(),
        ago(days=1),
    )
    for version in (1, 2, 3):
        sql(
            db,
            "INSERT INTO agent.story_states (persona_id, version, state, by, reason, created_at) "
            "VALUES (%s, %s, '{}', 'engine', 'x', %s)",
            PID,
            version,
            ago(days=1),
        )
    g = engine(db).genials[0]
    assert (g.published, g.rejected, g.dropped, g.failed) == (2, 2, 2, 1)
    assert (g.replies, g.nudges, g.nudges_taken, g.story_changes) == (1, 2, 1, 2)
    assert g.cost_usd == Decimal("2.00")  # the demo cost is not counted
    assert g.cost_per_post == Decimal("1.00")
    reasons = {(r.outcome, r.text): r.count for r in g.reasons}
    assert reasons == {
        ("dropped", "no page could be fetched"): 2,
        ("rejected", "off brand"): 2,
    }
    assert g.unexplained == 1  # the failed run has no reason


def test_the_days_have_the_total_cost_and_the_posts_made(db: str) -> None:
    seed(db)
    post(db, "published", ago(days=1))
    event(db, "1.50", ago(days=1), outcome="published", workflow_id="w1", run_id="r1")
    event(db, "0.50", ago(days=1), workflow_id="w2", run_id="r2", persona_id=None)
    by = {d.day: d for d in engine(db).days}
    yesterday = by[(NOW - timedelta(days=1)).date()]
    assert yesterday.cost_usd == Decimal("2.00") and yesterday.published == 1
    assert by[NOW.date()].cost_usd == 0
