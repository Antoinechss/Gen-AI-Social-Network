"""`personas hours` over real rows (ADR 0058): a spawned genial's hours change, a Drive genial is
refused, and a dry run touches nothing."""

import pytest

from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.personas.hours import HoursError, set_hours
from tests.integration.db import run_db
from tests.integration.test_db_costs import PID
from tests.integration.test_entitlements_store import spawned_genial

pytestmark = pytest.mark.integration


def test_a_spawned_genials_hours_change_and_a_dry_run_changes_nothing(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        await spawned_genial(db, sessions)
        repo = PostgresPersonaRepository(sessions)
        persona = await repo.get(PID)
        handle = persona.core.handle
        old = persona.core.posting_cadence.active_hours_utc
        said: list[str] = []
        assert (
            await set_hours(sessions, [handle], 9, 23, apply=False, say=said.append)
            == 1
        )
        assert (await repo.get(PID)).core.posting_cadence.active_hours_utc == old
        assert (
            await set_hours(sessions, [handle], 9, 23, apply=True, say=said.append) == 1
        )
        assert (await repo.get(PID)).core.posting_cadence.active_hours_utc == (9, 23)
        assert (
            await set_hours(sessions, [handle], 9, 23, apply=True, say=said.append) == 0
        )
        with pytest.raises(HoursError, match="no such genial"):
            await set_hours(sessions, ["nobody"], 9, 23, apply=True, say=said.append)

    run_db(db, scenario)


def test_a_genial_from_drive_is_refused(db: str) -> None:
    from tests.integration.test_db_costs import add_personas

    async def scenario(sessions: Sessions) -> None:
        await add_personas(sessions)  # no spawn points at it
        handle = (await PostgresPersonaRepository(sessions).get(PID)).core.handle
        with pytest.raises(HoursError, match="not a spawned genial"):
            await set_hours(sessions, [handle], 9, 23, apply=True, say=print)

    run_db(db, scenario)
