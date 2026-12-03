"""PostgresPersonaRepository: personas stored as validated JSONB in agent.personas."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from genai_social.agents.schemas.persona import Persona
from genai_social.db.agent_tables import PersonaRow
from genai_social.db.engine import Sessions
from genai_social.db.persona_upgrades import (
    PERSONA_SCHEMA_VERSION,
    PersonaSchemaVersionError,
    upgrade_persona_data,
)

__all__ = [
    "PERSONA_SCHEMA_VERSION",
    "PersonaNotFound",
    "PersonaSchemaVersionError",
    "PostgresPersonaRepository",
]


class PersonaNotFound(KeyError):
    pass


class PostgresPersonaRepository:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def get(self, persona_id: UUID) -> Persona:
        """Load a persona, upgrading (and writing back) data from older schema versions.

        No row lock: upgrades are deterministic, so concurrent readers write the same data.
        """
        async with self._sessions.begin() as session:
            row = await session.get(PersonaRow, persona_id)
            if row is None:
                raise PersonaNotFound(persona_id)
            return _load(row)

    async def all(self) -> tuple[Persona, ...]:
        """Every persona. Rows of the removed archetypes (ADR 0028) are left out."""
        query = (
            select(PersonaRow)
            .where(PersonaRow.archetype == "embodied")
            .order_by(PersonaRow.handle)
        )
        async with self._sessions.begin() as session:
            rows = (await session.scalars(query)).all()
            return tuple(_load(row) for row in rows)

    async def upsert(self, persona: Persona) -> None:
        """Insert or replace by id. The persona is re-validated before writing."""
        persona = Persona.model_validate(persona.model_dump())
        core = persona.core
        values = {
            "handle": core.handle,
            "status": core.status,
            "archetype": core.archetype,
            "data": persona.model_dump(mode="json"),
            "schema_version": PERSONA_SCHEMA_VERSION,
        }
        statement = insert(PersonaRow).values(id=core.id, **values)
        statement = statement.on_conflict_do_update(
            index_elements=[PersonaRow.id],
            set_={**values, "updated_at": func.now()},
        )
        async with self._sessions.begin() as session:
            await session.execute(statement)


def _load(row: PersonaRow) -> Persona:
    """Validate a row's persona; older versions are upgraded and the row updated
    (the caller's transaction commits the write-back). Newer versions are refused."""
    if row.schema_version == PERSONA_SCHEMA_VERSION:
        return Persona.model_validate(row.data)
    try:
        upgraded = upgrade_persona_data(row.data, row.schema_version)
    except PersonaSchemaVersionError as exc:
        raise PersonaSchemaVersionError(f"persona {row.id}: {exc}") from exc
    persona = Persona.model_validate(upgraded)
    row.data = persona.model_dump(mode="json")
    row.schema_version = PERSONA_SCHEMA_VERSION
    return persona
