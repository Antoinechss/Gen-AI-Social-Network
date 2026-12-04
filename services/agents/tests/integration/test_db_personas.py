"""PostgresPersonaRepository against a real database."""

from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from genai_social.agents.schemas.persona import Cadence, Persona
from genai_social.db.agent_tables import PersonaRow
from genai_social.db.engine import Sessions
from genai_social.db.persona_upgrades import PERSONA_UPGRADES
from genai_social.db.personas import (
    PERSONA_SCHEMA_VERSION,
    PersonaNotFound,
    PersonaSchemaVersionError,
    PostgresPersonaRepository,
)
from tests.factories import renamed
from tests.helpers import EMBODIED_KNOWLEDGE, OTHER_CHARACTER, THIRD_CHARACTER
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration


ALL = [
    EMBODIED_KNOWLEDGE,
    renamed(THIRD_CHARACTER, "hands_chef", id=uuid4()),
    renamed(OTHER_CHARACTER, "flatlay", id=uuid4()),
]


async def insert_raw(sessions: Sessions, **overrides: Any) -> None:
    values: dict[str, Any] = {
        "id": OTHER_CHARACTER.core.id,
        "handle": OTHER_CHARACTER.core.handle,
        "status": "active",
        "archetype": "embodied",
        "data": OTHER_CHARACTER.model_dump(mode="json"),
        "schema_version": PERSONA_SCHEMA_VERSION,
    }
    async with sessions.begin() as session:
        session.add(PersonaRow(**(values | overrides)))


def test_round_trip_for_every_archetype(db: str) -> None:
    async def scenario(sessions: Sessions) -> list[Persona]:
        repo = PostgresPersonaRepository(sessions)
        for persona in ALL:
            await repo.upsert(persona)
        return [await repo.get(p.core.id) for p in ALL]

    assert run_db(db, scenario) == ALL
    rows = sql(
        db, "SELECT handle, status, archetype, schema_version FROM agent.personas"
    )
    assert sorted(rows) == sorted(
        (p.core.handle, "active", p.core.archetype, PERSONA_SCHEMA_VERSION) for p in ALL
    )


def test_rows_of_removed_archetypes_are_not_listed(db: str) -> None:
    async def scenario(sessions: Sessions) -> tuple[Persona, ...]:
        await insert_raw(sessions, archetype="faceless", data={})
        return await PostgresPersonaRepository(sessions).all()

    assert run_db(db, scenario) == ()


def test_all_is_ordered_by_handle(db: str) -> None:
    async def scenario(sessions: Sessions) -> tuple[Persona, ...]:
        repo = PostgresPersonaRepository(sessions)
        for persona in ALL:
            await repo.upsert(persona)
        return await repo.all()

    assert [p.core.handle for p in run_db(db, scenario)] == sorted(
        p.core.handle for p in ALL
    )


def test_upsert_replaces_existing_persona(db: str) -> None:
    paused = OTHER_CHARACTER.model_copy(
        update={"core": OTHER_CHARACTER.core.model_copy(update={"status": "paused"})}
    )

    async def scenario(sessions: Sessions) -> Persona:
        repo = PostgresPersonaRepository(sessions)
        await repo.upsert(OTHER_CHARACTER)
        await repo.upsert(paused)
        return await repo.get(OTHER_CHARACTER.core.id)

    assert run_db(db, scenario) == paused
    [(count, status, updated_later)] = sql(
        db,
        "SELECT count(*), max(status), bool_and(updated_at >= created_at) "
        "FROM agent.personas",
    )
    assert (count, status, updated_later) == (1, "paused", True)


def test_get_missing_persona_raises(db: str) -> None:
    async def scenario(sessions: Sessions) -> Persona:
        return await PostgresPersonaRepository(sessions).get(uuid4())

    with pytest.raises(PersonaNotFound):
        run_db(db, scenario)


def test_invalid_jsonb_is_rejected_on_read(db: str) -> None:
    corrupted = OTHER_CHARACTER.model_dump(mode="json")
    corrupted["core"]["handle"] = "Not A Handle!"

    async def scenario(sessions: Sessions) -> Persona:
        await insert_raw(sessions, data=corrupted)
        return await PostgresPersonaRepository(sessions).get(OTHER_CHARACTER.core.id)

    with pytest.raises(ValidationError, match="handle"):
        run_db(db, scenario)


def test_unknown_schema_version_is_rejected_on_read(db: str) -> None:
    async def scenario(sessions: Sessions) -> Persona:
        await insert_raw(sessions, schema_version=PERSONA_SCHEMA_VERSION + 1)
        return await PostgresPersonaRepository(sessions).get(OTHER_CHARACTER.core.id)

    with pytest.raises(PersonaSchemaVersionError, match="expected 1"):
        run_db(db, scenario)


def v0_data() -> dict[str, Any]:
    """A persona in a made-up v0 shape: display_name was called `name`."""
    data = OTHER_CHARACTER.model_dump(mode="json")
    data["core"]["name"] = data["core"].pop("display_name")
    return data


def rename_name_to_display_name(data: dict[str, Any]) -> dict[str, Any]:
    core = dict(data["core"])
    core["display_name"] = core.pop("name")
    return data | {"core": core}


def stored(db: str) -> tuple[int, dict[str, Any]]:
    [(version, data)] = sql(db, "SELECT schema_version, data FROM agent.personas")
    assert isinstance(version, int) and isinstance(data, dict)
    return version, data


@pytest.mark.parametrize("read", ["get", "all"])
def test_older_schema_version_is_upgraded_and_written_back(
    db: str, read: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(PERSONA_UPGRADES, 0, rename_name_to_display_name)

    async def scenario(sessions: Sessions) -> Persona:
        await insert_raw(sessions, data=v0_data(), schema_version=0)
        repo = PostgresPersonaRepository(sessions)
        if read == "get":
            return await repo.get(OTHER_CHARACTER.core.id)
        [persona] = await repo.all()
        return persona

    assert run_db(db, scenario) == OTHER_CHARACTER
    version, data = stored(db)
    assert version == PERSONA_SCHEMA_VERSION
    assert data == OTHER_CHARACTER.model_dump(mode="json")


def test_older_version_without_upgrader_is_refused_and_left_untouched(db: str) -> None:
    async def scenario(sessions: Sessions) -> Persona:
        await insert_raw(sessions, data=v0_data(), schema_version=0)
        return await PostgresPersonaRepository(sessions).get(OTHER_CHARACTER.core.id)

    with pytest.raises(PersonaSchemaVersionError, match="no upgrade registered from"):
        run_db(db, scenario)
    assert stored(db) == (0, v0_data())


def test_upgrade_producing_invalid_data_is_not_written_back(
    db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(PERSONA_UPGRADES, 0, lambda data: data)  # forgets to rename

    async def scenario(sessions: Sessions) -> Persona:
        await insert_raw(sessions, data=v0_data(), schema_version=0)
        return await PostgresPersonaRepository(sessions).get(OTHER_CHARACTER.core.id)

    with pytest.raises(ValidationError, match="display_name"):
        run_db(db, scenario)
    assert stored(db) == (0, v0_data())


def test_upsert_validates_before_writing(db: str) -> None:
    # model_copy skips validation, so this persona posts too often.
    bad = Cadence.model_construct(posts_per_day=99, active_hours_utc=(8, 20))
    invalid = OTHER_CHARACTER.model_copy(
        update={
            "core": OTHER_CHARACTER.core.model_copy(update={"posting_cadence": bad})
        }
    )

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(invalid)

    with pytest.raises(ValidationError, match="posts_per_day"):
        run_db(db, scenario)
    assert sql(db, "SELECT count(*) FROM agent.personas") == [(0,)]


def test_handle_is_unique(db: str) -> None:
    clone = OTHER_CHARACTER.model_copy(
        update={"core": OTHER_CHARACTER.core.model_copy(update={"id": uuid4()})}
    )

    async def scenario(sessions: Sessions) -> None:
        repo = PostgresPersonaRepository(sessions)
        await repo.upsert(OTHER_CHARACTER)
        await repo.upsert(clone)

    with pytest.raises(IntegrityError, match="uq_personas_handle"):
        run_db(db, scenario)


def test_a_handle_used_by_another_persona_is_refused(db: str) -> None:
    """`personas sync` reports this: it never replaces a persona with another id."""

    async def scenario(sessions: Sessions) -> None:
        repo = PostgresPersonaRepository(sessions)
        await repo.upsert(OTHER_CHARACTER)
        core = OTHER_CHARACTER.core.model_copy(update={"id": uuid4()})
        with pytest.raises(IntegrityError):
            await repo.upsert(OTHER_CHARACTER.model_copy(update={"core": core}))

    run_db(db, scenario)
