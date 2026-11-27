"""Persona schema upgrade registry (pure; the DB write-back is an integration test)."""

from typing import Any

import pytest

from genai_social.db import persona_upgrades
from genai_social.db.persona_upgrades import (
    PERSONA_SCHEMA_VERSION,
    PERSONA_UPGRADES,
    PersonaSchemaVersionError,
    upgrade_persona_data,
)


def test_registry_is_empty_for_the_first_schema_version() -> None:
    assert PERSONA_SCHEMA_VERSION == 1
    assert PERSONA_UPGRADES == {}


def test_current_version_data_is_returned_unchanged() -> None:
    data = {"core": {"handle": "nova"}}
    assert upgrade_persona_data(data, PERSONA_SCHEMA_VERSION) is data


def test_steps_are_applied_in_order_up_to_current(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(persona_upgrades, "PERSONA_SCHEMA_VERSION", 3)
    monkeypatch.setitem(
        PERSONA_UPGRADES, 1, lambda d: d | {"steps": [*d["steps"], "1->2"]}
    )
    monkeypatch.setitem(
        PERSONA_UPGRADES, 2, lambda d: d | {"steps": [*d["steps"], "2->3"]}
    )

    data: dict[str, Any] = {"steps": []}
    assert upgrade_persona_data(data, 1) == {"steps": ["1->2", "2->3"]}
    assert upgrade_persona_data(data, 2) == {"steps": ["2->3"]}


def test_missing_step_is_an_error() -> None:
    with pytest.raises(
        PersonaSchemaVersionError,
        match="no upgrade registered from schema_version 0 to 1",
    ):
        upgrade_persona_data({}, 0)


def test_newer_than_current_is_refused() -> None:
    with pytest.raises(PersonaSchemaVersionError, match="newer than this code"):
        upgrade_persona_data({}, PERSONA_SCHEMA_VERSION + 1)
