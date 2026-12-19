"""The nudges owners paid for (`platform.genial_nudges`), read by the agents. Against a real
Postgres, $0."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from genai_social.db.engine import Sessions
from genai_social.db.nudges import PostgresNudges
from tests.integration.db import run_db, sql
from tests.integration.spawn_helpers import user
from tests.integration.test_db_costs import OID, PID, add_personas

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)


def nudge(db: str, owner: UUID, text: str, at: datetime, persona: UUID = PID) -> UUID:
    nudge_id = uuid4()
    sql(
        db,
        "INSERT INTO platform.genial_nudges (id, persona_id, user_id, text, created_at) "
        "VALUES (%s, %s, %s, %s, %s)",
        nudge_id,
        persona,
        owner,
        text,
        at,
    )
    return nudge_id


def test_unused_nudges_come_oldest_first_up_to_the_limit(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        await add_personas(sessions)
        owner = await asyncio.to_thread(lambda: user(db))
        ids = [
            await asyncio.to_thread(
                nudge, db, owner, f"idea {n}", NOW + timedelta(minutes=n)
            )
            for n in (2, 0, 1)
        ]
        found = await PostgresNudges(sessions).unused(PID, 2)
        assert [n.text for n in found] == ["idea 0", "idea 1"]
        assert [n.id for n in found] == [ids[1], ids[2]]

    run_db(db, scenario)


def test_marking_used_keeps_the_first_time_and_hides_them(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        await add_personas(sessions)
        store = PostgresNudges(sessions)
        owner = await asyncio.to_thread(lambda: user(db))
        first = await asyncio.to_thread(nudge, db, owner, "one", NOW)
        second = await asyncio.to_thread(nudge, db, owner, "two", NOW)
        await store.mark_used([first], NOW + timedelta(hours=1))
        await store.mark_used([first, second], NOW + timedelta(hours=2))  # again
        assert await store.unused(PID, 10) == []
        used = await asyncio.to_thread(
            lambda: sql(
                db,
                "SELECT used_at FROM platform.genial_nudges WHERE id = %s",
                first,
            )
        )
        [(first_used,)] = used
        assert first_used == NOW + timedelta(hours=1)  # not the second try's time
        await store.mark_used([], NOW)  # nothing to mark is nothing

    run_db(db, scenario)


def test_a_genial_only_sees_its_own_nudges(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        await add_personas(sessions)
        owner = await asyncio.to_thread(lambda: user(db))
        await asyncio.to_thread(nudge, db, owner, "for the other", NOW, OID)
        assert await PostgresNudges(sessions).unused(PID, 10) == []

    run_db(db, scenario)


def progress(db: str, nudge_id: UUID) -> tuple[object, ...]:
    [row] = sql(
        db,
        "SELECT stage, run_key, post_id FROM platform.genial_nudges WHERE id = %s",
        nudge_id,
    )
    return tuple(row)


def test_a_run_takes_films_and_gives_back_or_posts_a_nudge(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        await add_personas(sessions)
        store = PostgresNudges(sessions)
        owner = await asyncio.to_thread(lambda: user(db))
        first = await asyncio.to_thread(nudge, db, owner, "one", NOW)
        second = await asyncio.to_thread(nudge, db, owner, "two", NOW)

        await store.take(PID, "run-1", [first])
        await store.filming(PID, "run-1")
        await store.take(PID, "run-1", [first])  # planned again: still filming
        assert await asyncio.to_thread(progress, db, first) == (
            "filming",
            "run-1",
            None,
        )
        assert await asyncio.to_thread(progress, db, second) == (None, None, None)

        await store.take(PID, "run-1", [second])  # the run changes its mind
        assert await asyncio.to_thread(progress, db, first) == (None, None, None)
        assert await asyncio.to_thread(progress, db, second) == ("taken", "run-1", None)
        await store.take(PID, "run-1", [])  # its last try plans without one
        assert await asyncio.to_thread(progress, db, second) == (None, None, None)

        await store.take(PID, "run-2", [first])
        await store.release("run-2")  # the run ended without a post
        assert await asyncio.to_thread(progress, db, first) == (None, None, None)

        post = uuid4()
        await store.take(PID, "run-3", [first])
        await store.mark_used([first], NOW, post)
        await store.release("run-3")  # what it posted stays
        await store.take(PID, "run-4", [first])
        assert await asyncio.to_thread(progress, db, first) == (None, None, post)

    run_db(db, scenario)
