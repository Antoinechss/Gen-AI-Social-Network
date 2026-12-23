"""Owners' pauses (ADR 0076): what services/api wrote reaches the engine, a resume lifts only
the owner's pause, and a pause by the team takes over an owner's."""

import pytest

from genai_social.db.engine import Sessions
from genai_social.db.pauses import OWNER_PAUSED_BY, paused_personas
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.personas.owner_pauses import OwnerPauses, PausesSynced
from tests.integration.db import run_db, sql
from tests.integration.test_admin_agents import EMBODIED, HANDLE, PID, Switch, stores

pytestmark = pytest.mark.integration


async def remember(sessions: Sessions) -> None:
    await PostgresPersonaRepository(sessions).upsert(EMBODIED)


def sync(db: str, switch: Switch) -> PausesSynced:
    async def scenario(sessions: Sessions) -> PausesSynced:
        return await OwnerPauses(sessions, switch).run()

    return run_db(db, scenario)


def owner_pauses(db: str) -> None:
    sql(db, "INSERT INTO platform.genial_pauses (persona_id) VALUES (%s)", PID)


def owner_resumes(db: str) -> None:
    sql(db, "DELETE FROM platform.genial_pauses WHERE persona_id = %s", PID)


def pauses(db: str) -> list[tuple[object, ...]]:
    return sql(db, "SELECT persona_id, paused_by FROM agent.persona_pauses")


def test_an_owner_pause_reaches_the_engine_and_a_resume_lifts_it(db: str) -> None:
    run_db(db, remember)
    switch = Switch()
    assert sync(db, switch) == PausesSynced()

    owner_pauses(db)
    assert sync(db, switch).paused == [HANDLE]
    assert pauses(db) == [(PID, OWNER_PAUSED_BY)]
    assert sync(db, switch) == PausesSynced()  # done once
    assert run_db(db, paused_personas) == {PID}

    owner_resumes(db)
    assert sync(db, switch).resumed == [HANDLE]
    assert pauses(db) == []
    assert switch.calls == [("pause", HANDLE), ("resume", HANDLE, "active")]


def test_temporal_down_records_nothing_and_the_next_run_tries_again(db: str) -> None:
    run_db(db, remember)
    switch = Switch()
    owner_pauses(db)
    switch.fail = True
    assert sync(db, switch).unreachable == [HANDLE]
    assert pauses(db) == []
    switch.fail = False
    assert sync(db, switch).paused == [HANDLE]


def test_the_team_pause_takes_over_and_the_owner_cannot_lift_it(db: str) -> None:
    run_db(db, remember)
    switch = Switch()
    owner_pauses(db)
    sync(db, switch)

    async def team_pauses(sessions: Sessions) -> None:
        _, agents = stores(sessions)
        await agents.pause(HANDLE, "Too chatty", "antoine")

    run_db(db, team_pauses)
    assert pauses(db) == [(PID, "antoine")]
    owner_resumes(db)
    assert sync(db, switch) == PausesSynced()
    assert pauses(db) == [(PID, "antoine")]


def test_the_owner_pause_comes_back_when_the_team_lifts_theirs(db: str) -> None:
    run_db(db, remember)
    switch = Switch()

    async def team(sessions: Sessions) -> None:
        _, agents = stores(sessions)
        await agents.pause(HANDLE, "Too chatty", "antoine")
        await agents.resume(HANDLE, "Better", "antoine")

    owner_pauses(db)
    run_db(db, team)
    assert sync(db, switch).paused == [HANDLE]
    assert pauses(db) == [(PID, OWNER_PAUSED_BY)]


def test_a_genial_being_erased_or_archived_is_left_alone(db: str) -> None:
    run_db(db, remember)
    switch = Switch()
    owner_pauses(db)
    sql(
        db,
        "INSERT INTO platform.genial_deletions (persona_id, reason) VALUES (%s, 'owner')",
        PID,
    )
    assert sync(db, switch) == PausesSynced()
    sql(db, "DELETE FROM platform.genial_deletions")
    sync(db, switch)
    sql(
        db,
        "UPDATE agent.personas SET archived_at = now(), archived_by = 'owner', "
        "archived_reason = 'test' WHERE id = %s",
        PID,
    )
    owner_resumes(db)
    assert sync(db, switch).resumed == [HANDLE]
    assert switch.calls[-1] == ("resume", HANDLE, "archived")  # stays paused
