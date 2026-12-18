"""The App page's queries, over real rows."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from genai_social.admin.usage import DAYS, MAX_SESSION, PostgresUsageStore, Usage
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from tests.helpers import OTHER_CHARACTER
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)
TODAY = NOW.replace(hour=0)


def usage(db: str) -> Usage:
    async def scenario(sessions: Sessions) -> Usage:
        return await PostgresUsageStore(sessions).usage(NOW)

    return run_db(db, scenario)


def event(
    db: str, kind: str, who: object, at: datetime, session: object = None
) -> None:
    sql(
        db,
        "INSERT INTO platform.events (event_id, kind, user_id, session_id, occurred_at, "
        "post_id, watch_time_ms, completed) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        uuid4(),
        kind,
        who,
        session if kind != "post_view" else None,
        at,
        uuid4() if kind == "post_view" else None,
        1000 if kind == "post_view" else None,
        True if kind == "post_view" else None,
    )


def person(db: str, name: str, at: datetime) -> object:
    user = uuid4()
    sql(
        db,
        "INSERT INTO platform.users (id, username, created_at) VALUES (%s, %s, %s)",
        user,
        name,
        at,
    )
    return user


def test_an_empty_database_has_a_full_window_of_zeros(db: str) -> None:
    found = usage(db)
    assert len(found.days) == DAYS and found.days[-1].day == TODAY.date()
    assert all(day.daily_active == day.signups == day.views == 0 for day in found.days)
    assert found.cohorts == () and found.posts == () and found.genials == ()
    assert found.return_after_1 is None and found.average_session_minutes is None


def test_it_counts_active_people_weekly_active_signups_and_who_came_back(
    db: str,
) -> None:
    ago = lambda **d: NOW - timedelta(**d)
    jade = person(db, "jade", ago(days=8))
    sam = person(db, "sam", ago(days=3))
    for who, when in (
        (jade, ago(days=8)),
        (jade, ago(days=7)),  # back after 1 day
        (jade, ago(days=1)),  # back after 7 days
        (sam, ago(days=3)),
        (sam, ago(days=3, hours=1)),  # twice a day is one person
    ):
        event(db, "app_open", who, when, uuid4())
    found = usage(db)
    by = {day.day: day for day in found.days}
    assert by[(TODAY - timedelta(days=3)).date()].daily_active == 1
    assert by[(TODAY - timedelta(days=3)).date()].signups == 1
    # the 7 days ending 3 days ago hold jade (days 8 to 7 ago do not: 6 days back is day 9)
    assert by[(TODAY - timedelta(days=3)).date()].weekly_active == 2
    cohort = {c.day: c for c in found.cohorts}
    old = cohort[(TODAY - timedelta(days=8)).date()]
    assert (old.size, old.back_after_1, old.back_after_7) == (1, 1, 1)
    new = cohort[(TODAY - timedelta(days=3)).date()]
    assert (new.size, new.back_after_1, new.back_after_7) == (1, 0, None)
    assert found.return_after_1 == 0.5 and found.return_after_7 == 1.0


def test_a_session_is_an_open_with_its_close_and_a_killed_app_has_no_time(
    db: str,
) -> None:
    who = person(db, "jade", NOW - timedelta(days=2))
    start = NOW - timedelta(hours=5)
    closed, killed, forever = uuid4(), uuid4(), uuid4()
    event(db, "app_open", who, start, closed)
    event(db, "app_close", who, start + timedelta(minutes=12), closed)
    event(db, "app_open", who, start + timedelta(hours=1), killed)
    event(db, "app_open", who, start - timedelta(hours=1), forever)
    event(
        db,
        "app_close",
        who,
        start - timedelta(hours=1) + MAX_SESSION + timedelta(minutes=1),
        forever,
    )
    today = usage(db).days[-1]
    assert today.sessions == 3 and today.minutes == 12
    found = usage(db)
    assert found.sessions_closed == 1 and found.sessions_open == 2


def test_it_ranks_the_most_watched_posts_and_genials(db: str) -> None:
    async def personas(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)

    run_db(db, personas)
    pid = OTHER_CHARACTER.core.id
    loved, quiet = uuid4(), uuid4()
    for post, name in ((loved, "loved"), (quiet, "quiet")):
        sql(
            db,
            "INSERT INTO platform.posts (id, persona_id, format, topic, caption, media_uri, "
            "hashtags, status, published_at, created_at) VALUES (%s, %s, 'image', 't', %s, %s, %s, "
            "'published', %s, %s)",
            post,
            pid,
            f"caption {name}",
            f"fake://{name}",
            [],
            NOW,
            NOW,
        )
    jade = person(db, "jade", NOW - timedelta(days=2))
    for post, n in ((loved, 3), (quiet, 1)):
        for _ in range(n):
            sql(
                db,
                "INSERT INTO platform.views (view_id, post_id, user_id, watch_time_ms, completion, created_at) "
                "VALUES (%s, %s, %s, 60000, 1, %s)",
                uuid4(),
                post,
                jade,
                NOW - timedelta(hours=1),
            )
    sql(
        db,
        "INSERT INTO platform.reactions (user_id, post_id, type, created_at) VALUES (%s, %s, 'like', %s)",
        jade,
        loved,
        NOW,
    )
    found = usage(db)
    assert [p.caption for p in found.posts] == ["caption loved", "caption quiet"]
    assert (found.posts[0].views, found.posts[0].likes, found.posts[0].comments) == (
        3,
        1,
        0,
    )
    assert found.genials[0].views == 4 and found.genials[0].watched_minutes == 4
    today = found.days[-1]
    assert today.views == 4 and today.likes == 1
