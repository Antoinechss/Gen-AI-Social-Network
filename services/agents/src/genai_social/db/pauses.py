"""Which agents the admin paused (#167)."""

from uuid import UUID

from sqlalchemy import select

from genai_social.db.agent_tables import PersonaPauseRow
from genai_social.db.engine import Sessions


async def paused_personas(sessions: Sessions) -> frozenset[UUID]:
    async with sessions() as session:
        return frozenset(await session.scalars(select(PersonaPauseRow.persona_id)))
