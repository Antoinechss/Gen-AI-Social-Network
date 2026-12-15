"""Spawner codes and spawners, over real rows."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from genai_social.admin.moderation import ModerationError, ReasonRequired
from genai_social.admin.spawner_codes import PostgresSpawnerStore
from genai_social.db.engine import Sessions
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 15, 12, tzinfo=UTC)


def test_codes_are_made_listed_and_revoked_while_unused(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        store = PostgresSpawnerStore(sessions)
        with pytest.raises(ReasonRequired):
            await store.create(["ana@example.org"], "admin", NOW)
        with pytest.raises(ReasonRequired):
            await store.create([None] * 51, "admin", NOW)
        first, second, third = await store.create(["Ana", None, "Bo"], "admin", NOW)
        assert len({first.code, second.code, third.code}) == 3
        listed = {c.code: c for c in await store.codes()}
        assert listed[first.code].label == "Ana"
        assert listed[second.code].label is None
        await store.revoke(first.id, "admin", NOW)
        with pytest.raises(ModerationError):
            await store.revoke(first.id, "admin", NOW)
        states = {c.code: c.state for c in await store.codes()}
        assert states[first.code] == "revoked" and states[second.code] == "unused"
        assert first.code.startswith("GNL-")

    run_db(db, scenario)


def test_a_redeemed_code_cannot_be_revoked(db: str) -> None:
    user = uuid4()
    sql(db, f"INSERT INTO platform.users (id, username) VALUES ('{user}', 'sam')")

    async def scenario(sessions: Sessions) -> None:
        store = PostgresSpawnerStore(sessions)
        [code] = await store.create(["Ana"], "admin", NOW)
        sql(
            db,
            f"UPDATE platform.spawner_codes SET redeemed_by = '{user}', "
            "redeemed_at = now()",
        )
        with pytest.raises(ModerationError):
            await store.revoke(code.id, "admin", NOW)
        [shown] = await store.codes()
        assert (shown.state, shown.redeemed_by) == ("redeemed", "sam")

    run_db(db, scenario)


def test_a_spawner_is_made_and_granted_with_a_logged_reason(db: str) -> None:
    for name in ("sam", "ana"):
        sql(
            db,
            f"INSERT INTO platform.users (id, username) VALUES ('{uuid4()}', '{name}')",
        )

    async def scenario(sessions: Sessions) -> None:
        store = PostgresSpawnerStore(sessions)
        with pytest.raises(ReasonRequired):
            await store.make_spawner("sam", 0, "  ", "admin")
        with pytest.raises(ModerationError):
            await store.make_spawner("ghost", 0, "why", "admin")
        with pytest.raises(ModerationError):
            await store.grant("sam", 1, "why", "admin")  # not a spawner yet
        await store.make_spawner("@Sam", 4, "the owner's account", "admin")
        with pytest.raises(ModerationError):
            await store.make_spawner("sam", 0, "again", "admin")
        await store.grant("sam", 2, "more tests", "admin")
        await store.make_spawner("ana", 0, "a tester", "admin")
        by_name = {s.username: s for s in await store.spawners()}
        assert (by_name["sam"].allowance, by_name["sam"].left) == (7, 7)
        assert (by_name["ana"].allowance, by_name["ana"].left) == (1, 1)

    run_db(db, scenario)
    assert sql(
        db,
        "SELECT kind, delta, reason, granted_by FROM platform.spawner_grants "
        "ORDER BY created_at, kind",
    ) == [
        ("spawner", 4, "the owner's account", "admin"),
        ("bonus", 2, "more tests", "admin"),
        ("spawner", 0, "a tester", "admin"),
    ]
