"""The spawn tables' own rules: what the database refuses, and what leaves with a user
(docs/plans/spawn-wiring.md, PR 2)."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from psycopg.types.json import Jsonb

from tests.integration.db import sql

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)


def user(db: str, name: str = "ada") -> UUID:
    user_id = uuid4()
    sql(db, "INSERT INTO platform.users (id, username) VALUES (%s, %s)", user_id, name)
    return user_id


def spawn(db: str, user_id: UUID, **values: Any) -> UUID:
    spawn_id = uuid4()
    row = {
        "id": spawn_id,
        "user_id": user_id,
        "name": "Mochi",
        "verdict": "publish",
        "judged_at": NOW,
    } | values
    if "form" in row:
        row["form"] = Jsonb(row["form"])
    marks = ", ".join(["%s"] * len(row))
    sql(
        db,
        f"INSERT INTO platform.spawns ({', '.join(row)}) VALUES ({marks})",
        *row.values(),
    )
    return spawn_id


def count(db: str, table: str) -> int:
    return int(sql(db, f"SELECT count(*) FROM platform.{table}")[0][0])  # type: ignore[call-overload]


def refused(db: str, user_id: UUID, **values: Any) -> None:
    with pytest.raises(psycopg.errors.IntegrityError):
        spawn(db, user_id, **values)


def test_a_new_spawn_starts_queued_for_the_looks(db: str) -> None:
    spawn(db, user(db))
    assert sql(
        db,
        "SELECT status, step, queued_phase, phase_seq, ticket, tries_used, tries_max, "
        "intro_remakes_left, extra_cap_usd FROM platform.spawns",
    ) == [("creating", "queued", "looks", 0, "held", 0, 3, 1, 0)]


def test_a_user_has_one_active_spawn_and_a_new_one_after_it_ends(db: str) -> None:
    ada, bob = user(db), user(db, "bob")
    first = spawn(db, ada)
    refused(db, ada)  # a second, in any active status
    spawn(db, bob)  # another user is free
    sql(db, "UPDATE platform.spawns SET status = 'spawning' WHERE id = %s", first)
    refused(db, ada)
    sql(db, "UPDATE platform.spawns SET status = 'spawned' WHERE id = %s", first)
    spawn(db, ada)
    assert count(db, "spawns") == 3


def test_the_same_user_and_key_make_one_spawn(db: str) -> None:
    ada, key = user(db), uuid4()
    first = spawn(
        db, ada, idempotency_key=key, status="failed", failure_reason="timed_out"
    )
    refused(db, ada, idempotency_key=key)  # even though the first is over
    other = spawn(db, user(db, "bob"), idempotency_key=key)  # the key is per user
    assert first != other
    spawn(db, ada)  # no key: not a duplicate of anything
    assert count(db, "spawns") == 3


@pytest.mark.parametrize(
    "values",
    [
        {"status": "done"},
        {"step": "thinking"},
        {"verdict": "queue"},  # only a published form makes a spawn
        {"ticket": "paid"},
        {"queued_phase": "weekend"},
        {"intro_status": "loved"},
        {"failure_reason": "timed_out"},  # a reason without `failed`
        {"status": "failed"},  # `failed` without a reason
        {"status": "failed", "failure_reason": "other"},
        {"status": "looks_ready"},  # without an expiry
        {"expires_at": NOW},  # an expiry without `looks_ready`
        {"tries_used": 4},
        {"tries_max": 0},
        {"intro_remakes_left": 2},
        {"extra_cap_usd": -1},
    ],
)
def test_the_database_refuses_a_spawn_that_contradicts_itself(
    db: str, values: dict[str, Any]
) -> None:
    refused(db, user(db), **values)


def test_a_handle_belongs_to_one_spawn(db: str) -> None:
    ada, bob = user(db), user(db, "bob")
    spawn(db, ada, handle="mochi_cat")
    refused(db, bob, handle="mochi_cat")
    spawn(db, bob)  # no handle yet: many


def test_what_belongs_to_a_user_leaves_with_them(db: str) -> None:
    ada = user(db)
    sid = spawn(db, ada, form={"name": "Mochi"})
    look, voice = uuid4(), uuid4()
    sql(
        db,
        "INSERT INTO platform.spawn_looks (id, spawn_id, set_number, position, prompt, media_uri) "
        "VALUES (%s, %s, 1, 1, 'p', 'media://a.png')",
        look,
        sid,
    )
    sql(
        db,
        "INSERT INTO platform.spawn_voices (id, spawn_id, position, model, media_uri, seconds, clip_sha256) "
        "VALUES (%s, %s, 1, 'eleven-v3', 'media://a.mp3', 14.2, %s)",
        voice,
        sid,
        "a" * 64,
    )
    sql(
        db,
        "INSERT INTO platform.spawn_attempts (id, user_id, spawn_id, blocked) VALUES (%s, %s, %s, false)",
        uuid4(),
        ada,
        sid,
    )
    sql(
        db,
        "INSERT INTO platform.spawn_attempts (id, user_id, blocked) VALUES (%s, %s, true)",
        uuid4(),
        ada,
    )
    sql(
        db,
        "INSERT INTO platform.spawn_ticket_events (id, spawn_id, state, reason) VALUES (%s, %s, 'held', 'form judged')",
        uuid4(),
        sid,
    )
    sql(
        db,
        "INSERT INTO platform.spawn_approvals (id, spawn_id, user_id, provider, clip_sha256) VALUES (%s, %s, %s, 'fal', %s)",
        uuid4(),
        sid,
        ada,
        "a" * 64,
    )
    sql(
        db,
        "INSERT INTO platform.spawn_jobs (call_id, spawn_id, key, provider, model, kind, started_at, status) "
        "VALUES (%s, %s, 'k', 'fal', 'm', 'image', %s, 'sent')",
        uuid4(),
        sid,
        NOW,
    )
    sql(
        db,
        "UPDATE platform.spawns SET chosen_look_id = %s, chosen_voice_id = %s WHERE id = %s",
        look,
        voice,
        sid,
    )
    sql(db, "DELETE FROM platform.users WHERE id = %s", ada)
    for table in (
        "spawns",
        "spawn_looks",
        "spawn_voices",
        "spawn_attempts",
        "spawn_ticket_events",
        "spawn_approvals",
        "spawn_jobs",
    ):
        assert count(db, table) == 0, table


def test_a_replaced_look_or_voice_leaves_the_pick_empty_not_the_spawn(db: str) -> None:
    sid = spawn(db, user(db))
    look = uuid4()
    sql(
        db,
        "INSERT INTO platform.spawn_looks (id, spawn_id, set_number, position, prompt, media_uri) "
        "VALUES (%s, %s, 1, 1, 'p', 'media://a.png')",
        look,
        sid,
    )
    sql(db, "UPDATE platform.spawns SET chosen_look_id = %s WHERE id = %s", look, sid)
    sql(db, "DELETE FROM platform.spawn_looks WHERE id = %s", look)
    assert sql(db, "SELECT chosen_look_id FROM platform.spawns") == [(None,)]
    with pytest.raises(psycopg.errors.ForeignKeyViolation):  # not any look
        sql(db, "UPDATE platform.spawns SET chosen_voice_id = %s", uuid4())


def test_a_look_or_a_voice_has_a_place_and_one_place_is_one_file(db: str) -> None:
    sid = spawn(db, user(db))
    insert = (
        "INSERT INTO platform.spawn_looks (id, spawn_id, set_number, position, prompt, media_uri) "
        "VALUES (%s, %s, %s, %s, 'p', 'media://a.png')"
    )
    sql(db, insert, uuid4(), sid, 1, 1)
    for set_number, position in ((1, 1), (1, 4), (0, 1)):
        with pytest.raises(psycopg.errors.IntegrityError):
            sql(db, insert, uuid4(), sid, set_number, position)
    sql(db, insert, uuid4(), sid, 2, 1)  # a new set, the same place


def test_one_unused_approval_a_voice_and_a_new_one_once_used(db: str) -> None:
    ada = user(db)
    sid = spawn(db, ada)
    insert = (
        "INSERT INTO platform.spawn_approvals (id, spawn_id, user_id, provider, clip_sha256, call_id) "
        "VALUES (%s, %s, %s, 'fal', %s, %s)"
    )
    sql(db, insert, uuid4(), sid, ada, "b" * 64, None)
    with pytest.raises(psycopg.errors.UniqueViolation):
        sql(db, insert, uuid4(), sid, ada, "b" * 64, None)
    sql(db, insert, uuid4(), sid, ada, "c" * 64, None)  # another sample
    sql(
        db,
        "UPDATE platform.spawn_approvals SET call_id = %s WHERE clip_sha256 = %s",
        uuid4(),
        "b" * 64,
    )
    sql(
        db, insert, uuid4(), sid, ada, "b" * 64, None
    )  # used, so a new one can be given


def test_a_genial_outlives_its_spawn_row_and_its_user(db: str) -> None:
    ada = user(db)
    persona = uuid4()
    sql(
        db,
        "INSERT INTO agent.personas (id, handle, status, archetype, data, schema_version) VALUES (%s, 'mochi_cat', 'paused', 'embodied', %s, 1)",
        persona,
        Jsonb({}),
    )
    sid = spawn(db, ada, persona_id=persona, status="spawned")
    sql(db, "DELETE FROM platform.users WHERE id = %s", ada)
    assert count(db, "spawns") == 0
    assert sql(db, "SELECT handle FROM agent.personas") == [("mochi_cat",)]
    other = spawn(db, user(db, "bob"), persona_id=persona, status="spawned")
    sql(db, "DELETE FROM agent.personas WHERE id = %s", persona)
    assert sql(db, "SELECT persona_id FROM platform.spawns WHERE id = %s", other) == [
        (None,)
    ]
    assert sid != other
