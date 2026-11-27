"""Upgrades for stored persona JSON, one step per schema version.

To change Persona's JSON shape incompatibly: bump PERSONA_SCHEMA_VERSION and register
`PERSONA_UPGRADES[old_version] = fn`, where fn turns version-`old` data into
version-`old + 1` data. Stored rows are upgraded lazily on read and written back.
"""

from collections.abc import Callable
from typing import Any

PersonaData = dict[str, Any]
Upgrade = Callable[[PersonaData], PersonaData]

PERSONA_SCHEMA_VERSION = 1

PERSONA_UPGRADES: dict[int, Upgrade] = {}
"""from_version -> function producing from_version + 1 data. Empty: v1 is the first."""


class PersonaSchemaVersionError(RuntimeError):
    """Stored persona data can't be brought to the current schema version."""


def upgrade_persona_data(data: PersonaData, from_version: int) -> PersonaData:
    """Apply every registered step from `from_version` up to PERSONA_SCHEMA_VERSION."""
    if from_version > PERSONA_SCHEMA_VERSION:
        raise PersonaSchemaVersionError(
            f"schema_version {from_version} is newer than this code "
            f"(expected {PERSONA_SCHEMA_VERSION}); deploy newer code first"
        )
    for version in range(from_version, PERSONA_SCHEMA_VERSION):
        try:
            step = PERSONA_UPGRADES[version]
        except KeyError:
            raise PersonaSchemaVersionError(
                f"no upgrade registered from schema_version {version} to {version + 1}"
            ) from None
        data = step(data)
    return data
