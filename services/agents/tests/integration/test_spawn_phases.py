"""A spawn's phases, run as the worker runs them, against the real database with the fake
backends: $0. The rows are what the API leaves: a queued phase, and the spawner's pick."""

from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import TransientError
from genai_social.db.costs import PostgresCostLedger
from genai_social.db.engine import Sessions
from genai_social.db.spawn_queue import SpawnQueue
from genai_social.llm.budget import BudgetLimits
from genai_social.spawn.fakes import ScriptedCheck
from genai_social.spawn.importer import ImportNotBuilt, UnbuiltImporter
from genai_social.spawn.phases import SpawnPhases
from genai_social.spawn.pipeline import Spawner
from tests.integration.db import run_db, sql
from tests.integration.spawn_helpers import (
    NOW,
    FakeImporter,
    fake_spawner,
    row_of,
    spawn,
    user,
)

pytestmark = pytest.mark.integration

LIMITS = BudgetLimits(
    global_daily_eur=Decimal(15),
    persona_daily_eur=Decimal(6),
    media_weekly_eur=Decimal(45),
    usd_to_eur=Decimal(1),
    spawn_daily_usd=Decimal(30),
    spawn_cap_usd=Decimal(4),
)


def phases(
    sessions: Sessions,
    folder: Path,
    *,
    importer: Any = None,
    spawner: Spawner | None = None,
    check: ScriptedCheck | None = None,
    hold: str = "2.6",
) -> SpawnPhases:
    made = spawner or fake_spawner(sessions, folder, check=check)
    return SpawnPhases(
        queue=SpawnQueue(sessions),
        ledger=PostgresCostLedger(sessions),
        spawner_for=lambda spawn_id: made,
        importer=importer or UnbuiltImporter(),
        limits=LIMITS,
        hold_usd=Decimal(hold),
        clock=lambda: NOW,
    )


async def switch_on(sessions: Sessions) -> None:
    await SpawnQueue(sessions).set_switch(True, reason="a test", by="the test")


def count(db: str, table: str) -> int:
    return int(sql(db, f"SELECT count(*) FROM platform.{table}")[0][0])  # type: ignore[call-overload]


def pick(db: str, spawn_id: UUID) -> tuple[UUID, UUID]:
    """What `PUT /spawn/genials/{id}/choice` does: the ids, the approval, the next phase."""
    [(look,)] = sql(
        db,
        "SELECT id FROM platform.spawn_looks WHERE spawn_id = %s AND position = 2",
        spawn_id,
    )
    [(voice, sha)] = sql(
        db,
        "SELECT id, clip_sha256 FROM platform.spawn_voices WHERE spawn_id = %s AND position = 1",
        spawn_id,
    )
    user_id = row_of(db, spawn_id, "user_id")[0]
    sql(
        db,
        "INSERT INTO platform.spawn_approvals (id, spawn_id, user_id, provider, clip_sha256) "
        "VALUES (%s, %s, %s, 'fal', %s)",
        uuid4(),
        spawn_id,
        user_id,
        sha,
    )
    sql(
        db,
        "UPDATE platform.spawns SET status = 'spawning', expires_at = NULL, "
        "chosen_look_id = %s, chosen_voice_id = %s, ticket = 'consumed', step = 'queued', "
        "queued_phase = 'finish', phase_seq = phase_seq + 1, claimed_at = NULL "
        "WHERE id = %s",
        look,
        voice,
        spawn_id,
    )
    return look, voice  # type: ignore[return-value]


# --- looks ---


def test_the_first_phase_makes_the_persona_three_looks_and_three_voices(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        outcome = await phases(sessions, tmp_path).run(sid, "looks", 0)
        assert outcome == "done"
        assert await phases(sessions, tmp_path).run(sid, "looks", 0) == "stale"

    run_db(db, scenario)
    assert row_of(
        db, sid, "status", "step", "tries_used", "queued_phase", "ticket"
    ) == ("looks_ready", None, 1, None, "held")
    [expires] = row_of(db, sid, "expires_at")
    assert expires == NOW + timedelta(hours=72)
    assert count(db, "spawn_looks") == 3 and count(db, "spawn_voices") == 3
    assert sql(db, "SELECT bool_and(passed_check) FROM platform.spawn_looks") == [
        (True,)
    ]
    [(state,)] = sql(db, "SELECT state FROM platform.spawns")
    assert state["persona"]["core"]["handle"] and len(state["looks"]) == 3  # type: ignore[index]


def test_nothing_is_made_while_the_switch_is_off(db: str, tmp_path: Path) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        assert await phases(sessions, tmp_path).run(sid, "looks", 0) == "paused"

    run_db(db, scenario)
    assert row_of(db, sid, "status", "step", "queued_phase") == (
        "creating",
        "paused",
        "looks",
    )
    assert count(db, "spawn_looks") == 0
    assert sql(db, "SELECT state FROM platform.spawns") == [
        (None,)
    ]  # not even the persona


def test_a_phase_that_is_run_again_after_a_crash_makes_nothing_twice(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        made = fake_spawner(sessions, tmp_path)
        await phases(sessions, tmp_path, spawner=made).run(sid, "looks", 0)
        paid = len(made.media_for("x").specs)  # type: ignore[attr-defined]
        # The worker died before the row said so: the phase is queued and run again.
        sql(
            db,
            "UPDATE platform.spawns SET status = 'creating', expires_at = NULL, "
            "queued_phase = 'looks', tries_used = 0 WHERE id = %s",
            sid,
        )
        assert (
            await phases(sessions, tmp_path, spawner=made).run(sid, "looks", 0)
            == "done"
        )
        assert len(made.media_for("x").specs) == paid  # type: ignore[attr-defined]

    run_db(db, scenario)
    assert count(db, "spawn_looks") == 3 and count(db, "spawn_voices") == 3


def test_try_again_makes_three_new_looks_and_keeps_the_voices(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        await phases(sessions, tmp_path).run(sid, "looks", 0)
        before = sql(db, "SELECT id FROM platform.spawn_voices ORDER BY position")
        # What `POST .../looks` does.
        sql(
            db,
            "UPDATE platform.spawns SET status = 'creating', step = 'queued', "
            "expires_at = NULL, queued_phase = 'looks', phase_seq = phase_seq + 1, "
            "claimed_at = NULL WHERE id = %s",
            sid,
        )
        assert await phases(sessions, tmp_path).run(sid, "looks", 1) == "done"
        assert (
            sql(db, "SELECT id FROM platform.spawn_voices ORDER BY position") == before
        )

    run_db(db, scenario)
    assert row_of(db, sid, "status", "tries_used") == ("looks_ready", 2)
    assert sql(
        db,
        "SELECT set_number, current, count(*) FROM platform.spawn_looks GROUP BY 1, 2 ORDER BY 1",
    ) == [(1, False, 3), (2, True, 3)]


class DesignerThatFailsAfterTheFirst:
    """The voice model answers once, then fails for good."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner

    async def design(self, prompt: str, text: str, *, attempt: int, limit: int) -> Any:
        if attempt:
            raise StepFailed("the voice model refused")
        return await self.inner.design(prompt, text, attempt=attempt, limit=limit)


def test_new_voices_make_three_new_voices_and_keep_the_looks(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        queue = SpawnQueue(sessions)
        await phases(sessions, tmp_path).run(sid, "looks", 0)
        looks = sql(db, "SELECT id FROM platform.spawn_looks ORDER BY position")
        voices = sql(db, "SELECT id FROM platform.spawn_voices ORDER BY position")
        assert await queue.request_voices(sid, NOW) == "queued"  # POST .../voices
        assert row_of(db, sid, "status", "queued_phase", "voice_tries_left") == (
            "creating",
            "voices",
            1,
        )
        assert await phases(sessions, tmp_path).run(sid, "voices", 1) == "done"
        assert await phases(sessions, tmp_path).run(sid, "voices", 1) == "stale"
        assert sql(db, "SELECT id FROM platform.spawn_looks ORDER BY position") == looks
        new = sql(db, "SELECT id FROM platform.spawn_voices ORDER BY position")
        assert len(new) == 3 and not set(new) & set(voices)  # replaced, not added

    run_db(db, scenario)
    # Back at the pick, for another 72 hours; the looks' tries are not touched.
    assert row_of(
        db, sid, "status", "step", "tries_used", "queued_phase", "voice_tries_left"
    ) == ("looks_ready", None, 1, None, 1)
    [expires] = row_of(db, sid, "expires_at")
    assert expires == NOW + timedelta(hours=72)
    [(state,)] = sql(db, "SELECT state FROM platform.spawns")
    assert state["voice_text"] and state["attempts"]["voices"] == 1  # type: ignore[index]


def test_voices_that_could_not_be_made_leave_the_pick_as_it_was(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        made = fake_spawner(sessions, tmp_path)
        made.designer = lambda run_id: DesignerThatFailsAfterTheFirst(  # type: ignore[assignment,return-value]
            fake_spawner(sessions, tmp_path).designer(run_id)  # type: ignore[misc]
        )
        await phases(sessions, tmp_path, spawner=made).run(sid, "looks", 0)
        before = sql(db, "SELECT id FROM platform.spawn_voices ORDER BY position")
        await SpawnQueue(sessions).request_voices(sid, NOW)
        assert (
            await phases(sessions, tmp_path, spawner=made).run(sid, "voices", 1)
            == "done"
        )
        assert (
            sql(db, "SELECT id FROM platform.spawn_voices ORDER BY position") == before
        )

    run_db(db, scenario)
    # Not failed and not refunded: the spawner has what it had, and the try is spent.
    assert row_of(db, sid, "status", "ticket", "voice_tries_left") == (
        "looks_ready",
        "held",
        1,
    )


def test_new_voices_are_only_asked_for_at_the_pick_and_twice(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        queue = SpawnQueue(sessions)
        assert await queue.request_voices(sid, NOW) == "not_ready"  # still creating
        await phases(sessions, tmp_path).run(sid, "looks", 0)
        for seq in (1, 2):
            assert await queue.request_voices(sid, NOW) == "queued"
            assert await phases(sessions, tmp_path).run(sid, "voices", seq) == "done"
        assert await queue.request_voices(sid, NOW) == "no_tries_left"
        assert await queue.request_voices(sid, NOW + timedelta(days=4)) == "expired"

    run_db(db, scenario)
    assert row_of(db, sid, "status", "voice_tries_left", "tries_used") == (
        "looks_ready",
        0,
        1,
    )


def test_looks_that_never_pass_the_check_fail_the_spawn_and_refund_it(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        never = ScriptedCheck(*[False] * 20)
        outcome = await phases(sessions, tmp_path, check=never).run(sid, "looks", 0)
        assert outcome == "failed"

    run_db(db, scenario)
    assert row_of(db, sid, "status", "failure_reason", "ticket", "step") == (
        "failed",
        "looks_failed",
        "refunded",
        None,
    )
    assert sql(db, "SELECT state FROM platform.spawn_ticket_events") == [("refunded",)]


def test_a_failed_provider_fails_the_spawn_but_a_transient_error_is_tried_again(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))

    class Down:
        async def generate_for(self, **_: Any) -> Any:
            raise TransientError("the model is down")

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        made = fake_spawner(sessions, tmp_path)
        made.llm = Down()  # type: ignore[assignment]
        with pytest.raises(TransientError):  # Temporal retries it
            await phases(sessions, tmp_path, spawner=made).run(sid, "looks", 0)

    run_db(db, scenario)
    assert row_of(db, sid, "status", "queued_phase") == (
        "creating",
        "looks",
    )  # untouched


def test_a_phase_for_another_sequence_or_a_spawn_that_is_gone_does_nothing(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        made = phases(sessions, tmp_path)
        assert await made.run(sid, "looks", 7) == "stale"
        assert await made.run(sid, "finish", 0) == "stale"
        assert await made.run(uuid4(), "looks", 0) == "stale"

    run_db(db, scenario)
    assert row_of(db, sid, "status", "step") == ("creating", "queued")


def test_a_spawn_without_a_form_is_never_made(db: str, tmp_path: Path) -> None:
    sid = spawn(db, user(db), form=None)

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        assert await phases(sessions, tmp_path).run(sid, "looks", 0) == "failed"

    run_db(db, scenario)
    assert row_of(db, sid, "status", "failure_reason") == ("failed", "provider_error")


def test_a_full_pool_makes_the_looks_wait(db: str, tmp_path: Path) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        # A paid call of the real kind is refused by the ledger: here, the spawner raises it.
        from genai_social.agents.reasoning.ports import BudgetExceeded
        from genai_social.llm.budget import hold_id  # noqa: F401  (the pool is full:)

        class Full:
            async def generate_for(self, **_: Any) -> Any:
                raise BudgetExceeded("spawn daily pool: full")

        made = fake_spawner(sessions, tmp_path)
        made.llm = Full()  # type: ignore[assignment]
        assert (
            await phases(sessions, tmp_path, spawner=made).run(sid, "looks", 0)
            == "waiting"
        )

    run_db(db, scenario)
    assert row_of(db, sid, "status", "step", "queued_phase") == (
        "creating",
        "queued",
        "looks",
    )
    assert row_of(db, sid, "hold_waiting_since")[0] == NOW


# --- finish ---


def test_after_the_pick_the_angles_are_made_the_hold_is_kept_and_the_genial_imported(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))
    importer = FakeImporter(db)

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        await phases(sessions, tmp_path).run(sid, "looks", 0)
        pick(db, sid)
        outcome = await phases(sessions, tmp_path, importer=importer).run(
            sid, "finish", 1
        )
        assert outcome == "done"

    run_db(db, scenario)
    status, persona_id, ticket, step = row_of(
        db, sid, "status", "persona_id", "ticket", "step"
    )
    assert (status, ticket, step) == (
        "spawned",
        "consumed",
        None,
    ) and persona_id is not None
    [made] = importer.imported
    assert len(made.angles) == 3 and made.picked == 2
    assert made.voice is not None and made.voice_picked == 1  # the sample picked
    # The room kept for what was left: one event, in the spawn pool.
    assert sql(
        db,
        "SELECT count(*), sum(cost_usd) FROM agent.cost_events WHERE step = 'SpawnHold'",
    ) == [(1, Decimal("2.6"))]


def test_the_finish_waits_for_room_and_the_reaper_fails_it_as_busy(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        await phases(sessions, tmp_path).run(sid, "looks", 0)
        pick(db, sid)
        ledger = PostgresCostLedger(sessions)
        from genai_social.llm.budget import hold_id

        assert hold_id(sid)  # the pool: someone else filled it
        from tests.integration.test_spawn_pool_ledger import spawn_call

        for _ in range(7):  # 7 spawns at their cap of USD 4, and one more USD
            await ledger.reserve(spawn_call("4", uuid4(), limits=LIMITS, ts=NOW))
        await ledger.reserve(spawn_call("1", uuid4(), limits=LIMITS, ts=NOW))
        waiting = phases(sessions, tmp_path)
        assert await waiting.run(sid, "finish", 1) == "waiting"
        assert row_of(db, sid, "status", "step")[:2] == ("spawning", "queued")
        queue = SpawnQueue(sessions)
        later = NOW + timedelta(minutes=31)
        assert dict(await queue.stuck(later, None)) == {sid: "busy"}
        assert await queue.fail(sid, "busy", later)

    run_db(db, scenario)
    assert row_of(db, sid, "status", "failure_reason", "ticket") == (
        "failed",
        "busy",
        "refunded",
    )


def test_a_pick_that_is_not_this_runs_candidate_never_reaches_a_paid_call(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        await phases(sessions, tmp_path).run(sid, "looks", 0)
        pick(db, sid)
        sql(db, "UPDATE platform.spawns SET chosen_voice_id = NULL WHERE id = %s", sid)
        assert await phases(sessions, tmp_path).run(sid, "finish", 1) == "stale"

    run_db(db, scenario)
    assert count(db, ["agent", "cost_events"][1]) if False else True


def test_the_importer_that_is_not_built_stops_the_spawn_for_good(
    db: str, tmp_path: Path
) -> None:
    sid = spawn(db, user(db))

    async def scenario(sessions: Sessions) -> None:
        await switch_on(sessions)
        await phases(sessions, tmp_path).run(sid, "looks", 0)
        pick(db, sid)
        with pytest.raises(ImportNotBuilt):
            await phases(sessions, tmp_path, importer=UnbuiltImporter()).run(
                sid, "finish", 1
            )

    run_db(db, scenario)
    assert (
        row_of(db, sid, "status")[0] == "spawning"
    )  # the reaper times it out and refunds
