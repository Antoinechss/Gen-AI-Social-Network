"""The dispatcher's claims, the phases' endings, the reaper, and the switch, in the real
database."""

import asyncio
from datetime import timedelta
from uuid import UUID, uuid4

import pytest

from genai_social.db.engine import Sessions
from genai_social.db.spawn_queue import (
    EXPIRES_AFTER,
    LEASE,
    MAX_RUNNING,
    SpawnQueue,
)
from tests.integration.db import run_db, sql
from tests.integration.spawn_helpers import NOW, row_of, spawn, user

pytestmark = pytest.mark.integration


def make(db: str, count: int) -> list[UUID]:
    return [spawn(db, user(db, f"user_{n}")) for n in range(count)]


# --- The switch ---


def test_the_switch_starts_off_and_needs_a_reason_and_a_name(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        queue = SpawnQueue(sessions)
        assert not await queue.enabled()  # seeded off
        with pytest.raises(ValueError):
            await queue.set_switch(True, reason=" ", by="me")
        with pytest.raises(ValueError):
            await queue.set_switch(True, reason="go", by="")
        await queue.set_switch(True, reason="the owner's go", by="Antoine")
        assert await queue.enabled()
        enabled, changed_at = await queue.switched()
        assert enabled and changed_at is not None
        await queue.set_switch(False, reason="a problem", by="Antoine")
        assert not await queue.enabled()

    run_db(db, scenario)
    assert sql(
        db, "SELECT name, enabled, reason, changed_by FROM platform.switches"
    ) == [("spawns", False, "a problem", "Antoine")]


def test_a_missing_switch_row_is_off(db: str) -> None:
    sql(db, "DELETE FROM platform.switches")

    async def scenario(sessions: Sessions) -> None:
        assert not await SpawnQueue(sessions).enabled()

    run_db(db, scenario)


# --- Claims ---


def test_a_phase_is_claimed_once_and_again_only_when_its_claim_is_stale(
    db: str,
) -> None:
    [one] = make(db, 1)

    async def scenario(sessions: Sessions) -> None:
        queue = SpawnQueue(sessions)
        [claim] = await queue.claim(NOW)
        assert (claim.spawn_id, claim.phase, claim.seq) == (one, "looks", 0)
        assert claim.workflow_id == f"spawn-{one}-looks-0"
        assert await queue.claim(NOW + LEASE / 2) == []  # running
        [again] = await queue.claim(NOW + LEASE * 2)  # its claim went stale
        assert again.workflow_id == claim.workflow_id  # the same workflow id

    run_db(db, scenario)


def test_two_dispatchers_never_claim_the_same_phase(db: str) -> None:
    make(db, 6)

    async def scenario(sessions: Sessions) -> None:
        queue = SpawnQueue(sessions)
        claims = await asyncio.gather(
            *(queue.claim(NOW, max_running=10) for _ in range(4))
        )
        ids = [c.spawn_id for found in claims for c in found]
        assert len(ids) == len(set(ids)) == 6

    run_db(db, scenario)


def test_only_so_many_spawns_run_at_the_same_time(db: str) -> None:
    make(db, MAX_RUNNING + 2)

    async def scenario(sessions: Sessions) -> None:
        queue = SpawnQueue(sessions)
        assert len(await queue.claim(NOW)) == MAX_RUNNING
        assert await queue.claim(NOW) == []  # the others wait, still `creating`

    run_db(db, scenario)
    assert sql(db, "SELECT count(*) FROM platform.spawns WHERE claimed_at IS NULL") == [
        (2,)
    ]


def test_queued_spawns_say_paused_while_the_switch_is_off(db: str) -> None:
    [one] = make(db, 1)

    async def scenario(sessions: Sessions) -> None:
        queue = SpawnQueue(sessions)
        await queue.show_paused(True)
        assert row_of(db, one, "step") == ("paused",)
        await queue.show_paused(False)
        assert row_of(db, one, "step") == ("queued",)

    run_db(db, scenario)


# --- A phase's endings ---


def test_looks_ready_counts_the_set_sets_the_expiry_and_ends_the_phase(db: str) -> None:
    [one] = make(db, 1)

    async def scenario(sessions: Sessions) -> None:
        queue = SpawnQueue(sessions)
        await queue.claim(NOW)
        assert not await queue.looks_ready(one, 5, NOW)  # not the phase queued now
        assert await queue.looks_ready(one, 0, NOW)
        assert not await queue.looks_ready(one, 0, NOW)  # only once

    run_db(db, scenario)
    assert row_of(
        db,
        one,
        "status",
        "step",
        "tries_used",
        "expires_at",
        "queued_phase",
        "claimed_at",
    ) == ("looks_ready", None, 1, NOW + EXPIRES_AFTER, None, None)


def test_a_try_again_after_the_last_set_cannot_end_a_phase(db: str) -> None:
    [one] = make(db, 1)
    sql(db, "UPDATE platform.spawns SET tries_used = 3 WHERE id = %s", one)

    async def scenario(sessions: Sessions) -> None:
        assert not await SpawnQueue(sessions).looks_ready(one, 0, NOW)

    run_db(db, scenario)


def test_a_failed_spawn_is_refunded_with_its_history_and_a_genial_never_fails(
    db: str,
) -> None:
    [one, two] = make(db, 2)
    sql(db, "UPDATE platform.spawns SET status = 'spawned' WHERE id = %s", two)

    async def scenario(sessions: Sessions) -> None:
        queue = SpawnQueue(sessions)
        assert await queue.fail(one, "provider_error", NOW)
        assert not await queue.fail(one, "timed_out", NOW)  # already over
        assert not await queue.fail(two, "timed_out", NOW)  # it exists

    run_db(db, scenario)
    assert row_of(
        db, one, "status", "failure_reason", "ticket", "queued_phase", "step"
    ) == ("failed", "provider_error", "refunded", None, None)
    assert sql(db, "SELECT state FROM platform.spawn_ticket_events") == [("refunded",)]
    assert row_of(db, two, "status", "ticket") == ("spawned", "held")


def test_a_phase_that_cannot_go_on_stays_queued(db: str) -> None:
    [one] = make(db, 1)

    async def scenario(sessions: Sessions) -> None:
        queue = SpawnQueue(sessions)
        await queue.claim(NOW)
        await queue.requeue(one, 0, "queued", NOW, waiting=True)
        await queue.requeue(one, 0, "queued", NOW + timedelta(minutes=5), waiting=True)
        [again] = await queue.claim(NOW)  # claimable again at once
        assert again.spawn_id == one

    run_db(db, scenario)
    # The wait began the first time and isn't moved by the next.
    assert row_of(db, one, "hold_waiting_since") == (NOW,)


# --- The reaper ---


def test_looks_nobody_picked_expire_and_the_ticket_is_released(db: str) -> None:
    [one, fresh] = make(db, 2)
    for spawn_id, expires in (
        (one, NOW - timedelta(minutes=1)),
        (fresh, NOW + timedelta(hours=1)),
    ):
        sql(
            db,
            "UPDATE platform.spawns SET status = 'looks_ready', expires_at = %s, "
            "queued_phase = NULL WHERE id = %s",
            expires,
            spawn_id,
        )

    async def scenario(sessions: Sessions) -> None:
        assert await SpawnQueue(sessions).expire(NOW) == [one]

    run_db(db, scenario)
    assert row_of(db, one, "status", "ticket", "expires_at") == (
        "expired",
        "released",
        None,
    )
    assert row_of(db, fresh, "status", "ticket")[0] == "looks_ready"


def test_a_spawn_stuck_too_long_fails_but_not_for_the_time_the_switch_was_off(
    db: str,
) -> None:
    [creating, spawning, waiting, recent] = make(db, 4)
    old = NOW - timedelta(hours=2)
    sql(db, "UPDATE platform.spawns SET updated_at = %s WHERE id = %s", old, creating)
    sql(
        db,
        "UPDATE platform.spawns SET updated_at = %s, status = 'spawning' WHERE id = %s",
        old,
        spawning,
    )
    sql(
        db,
        "UPDATE platform.spawns SET updated_at = %s, status = 'spawning', "
        "hold_waiting_since = %s WHERE id = %s",
        NOW - timedelta(minutes=2),
        NOW - timedelta(minutes=40),
        waiting,
    )
    sql(db, "UPDATE platform.spawns SET updated_at = %s WHERE id = %s", NOW, recent)

    async def scenario(sessions: Sessions) -> None:
        queue = SpawnQueue(sessions)
        found = dict(await queue.stuck(NOW, None))
        assert found == {creating: "timed_out", spawning: "timed_out", waiting: "busy"}
        # The switch was turned on a minute ago: nothing waited long enough since.
        young = dict(await queue.stuck(NOW, NOW - timedelta(minutes=1)))
        assert creating not in young and spawning not in young
        assert young == {waiting: "busy"}  # a wait for room still counts

    run_db(db, scenario)


def test_a_phase_ends_only_the_phase_it_was_started_for(db: str) -> None:
    [one] = make(db, 1)

    async def scenario(sessions: Sessions) -> None:
        queue = SpawnQueue(sessions)
        # The API queued a new phase meanwhile (a new sequence number).
        sql(db, "UPDATE platform.spawns SET phase_seq = 1 WHERE id = %s", one)
        assert not await queue.looks_ready(one, 0, NOW)
        assert not await queue.spawned(one, 0, uuid4(), NOW)

    run_db(db, scenario)
    assert row_of(db, one, "status", "queued_phase", "phase_seq") == (
        "creating",
        "looks",
        1,
    )
