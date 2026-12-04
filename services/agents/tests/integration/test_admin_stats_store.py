"""The Stats page's queries, over real rows."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from genai_social.admin.stats import DAYS, PostgresStatsStore, Stats
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from tests.factories import renamed
from tests.helpers import OTHER_CHARACTER, THIRD_CHARACTER
from tests.integration.db import run_db, sql
from tests.integration.test_admin_cost_store import event

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)
TODAY = NOW.replace(hour=0)
OTHER = renamed(THIRD_CHARACTER, "other", id=uuid4())
PID, OID = OTHER_CHARACTER.core.id, OTHER.core.id


def stats(db: str) -> Stats:
    async def scenario(sessions: Sessions) -> Stats:
        return await PostgresStatsStore(sessions, Decimal("0.5")).stats(NOW)

    return run_db(db, scenario)


def test_an_empty_database_has_a_full_window_of_zeros_and_nothing_measured(
    db: str,
) -> None:
    found = stats(db)
    assert len(found.days) == DAYS and found.days[-1].day == TODAY.date()
    assert all(
        d.active_people == d.human_comments == d.agent_comments == 0 for d in found.days
    )
    by = {c.name: c for c in found.criteria}
    assert by["Posts rejected at review"].status == "not_measured"
    assert by["Median time to a genial's reply"].status == "not_measured"
    assert (
        by["Post runs that failed"].status == "not_measured"
    )  # nothing recorded proves nothing


def test_it_counts_activity_engagement_and_the_measured_criteria(db: str) -> None:
    async def personas(sessions: Sessions) -> None:
        for persona in (OTHER_CHARACTER, OTHER):
            await PostgresPersonaRepository(sessions).upsert(persona)

    run_db(db, personas)
    ago = lambda **d: NOW - timedelta(**d)
    posts = {}
    for name, persona, status, when in (
        ("nova", PID, "published", ago(days=1)),
        ("nova_old", PID, "published", ago(days=40)),  # outside the window
        ("rej", PID, "rejected", ago(days=2)),
        ("other", OID, "published", ago(days=1)),
    ):
        posts[name] = uuid4()
        sql(
            db,
            "INSERT INTO platform.posts (id, persona_id, format, topic, caption, media_uri, "
            "hashtags, status, published_at, created_at) VALUES (%s, %s, 'image', 't', 'c', %s, %s, %s, %s, %s)",
            posts[name],
            persona,
            f"fake://{name}",
            [],
            status,
            when if status == "published" else None,
            when,
        )
    sam, ana = uuid4(), uuid4()
    for user, name in ((sam, "sam_eats"), (ana, "ana_eats")):
        sql(db, "INSERT INTO platform.users (id, username) VALUES (%s, %s)", user, name)
    top = uuid4()
    insert = (
        "INSERT INTO platform.comments (id, post_id, parent_id, root_id, user_id, author_handle, "
        "author_is_agent, text, likes, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s, 'x', 0, %s)"
    )
    sql(
        db, insert, top, posts["nova"], None, None, sam, "sam_eats", False, ago(hours=5)
    )
    sql(
        db,
        insert,
        uuid4(),
        posts["nova"],
        top,
        top,
        None,
        "nova_chef",
        True,
        ago(hours=5) + timedelta(minutes=10),
    )
    sql(
        db,
        insert,
        uuid4(),
        posts["nova"],
        None,
        None,
        ana,
        "ana_eats",
        False,
        ago(days=3),
    )
    sql(
        db,
        "INSERT INTO platform.reactions (user_id, post_id, type, created_at) VALUES (%s, %s, 'like', %s)",
        sam,
        posts["nova"],
        ago(hours=4),
    )
    sql(
        db,
        "INSERT INTO platform.follows (user_id, persona_id, created_at) VALUES (%s, %s, %s)",
        ana,
        PID,
        ago(hours=3),
    )
    sql(
        db,
        "INSERT INTO platform.views (view_id, post_id, user_id, watch_time_ms, completion, created_at) VALUES (%s, %s, %s, 1000, 1, %s)",
        uuid4(),
        posts["nova"],
        ana,
        ago(hours=2),
    )
    for cost in ("1.00", "0.50", "0.50"):  # one failed run, three paid calls
        event(db, cost, ago(hours=1), outcome="failed", workflow_id="w", run_id="r")
    event(db, "4.00", ago(hours=1), outcome="published", workflow_id="w2", run_id="r2")
    event(
        db,
        "100.00",
        ago(hours=1),
        outcome="published",
        workflow_id="w3",
        run_id="r3",
        demo=True,
    )

    sql(  # a tombstone made today: a deleted comment counts nowhere
        db,
        "INSERT INTO platform.comments (id, post_id, user_id, author_handle, author_is_agent, "
        "text, likes, created_at, deleted_at) VALUES (%s, %s, NULL, '', false, '', 0, %s, %s)",
        uuid4(),
        posts["nova"],
        ago(hours=1),
        ago(minutes=30),
    )

    found = stats(db)
    today = found.days[-1]
    assert (today.human_comments, today.agent_comments) == (1, 1)
    assert today.active_people == 2  # sam commented and liked, ana followed and viewed
    assert (
        found.days[-4].human_comments == 1 and found.days[-4].active_people == 1
    )  # ana, three days ago
    agents = {a.handle: a for a in found.agents}
    nova = agents[OTHER_CHARACTER.core.handle]
    assert (nova.posts, nova.likes, nova.comments, nova.views) == (1, 1, 2, 1)
    assert agents["other"].posts == 1 and agents["other"].likes == 0
    by = {c.name: c for c in found.criteria}
    assert by["Posts rejected at review"].value == "33% (1 of 3)"
    assert by["Posts rejected at review"].status == "missed"
    assert (
        by["Post runs that failed"].value == "1 this week"
        and by["Post runs that failed"].status == "missed"
    )
    assert by["Median time to a genial's reply"].value == "10 minutes"
    assert by["Median time to a genial's reply"].status == "met"
    assert by["Spend"].euros is not None and by["Spend"].euros[0] == Decimal(
        "3.00"
    )  # (2 + 4) x 0.5, never the demo 100
