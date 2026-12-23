"""Which agents are paused: by the admin (#167), or by their owner (ADR 0076)."""

from uuid import UUID

from sqlalchemy import select

from genai_social.db.agent_tables import PersonaPauseRow
from genai_social.db.engine import Sessions

OWNER_PAUSED_BY = "owner"
"""`paused_by` of an owner's pause (personas/owner_pauses.py): only those are lifted when
the owner resumes. A pause by the team takes over one (admin/agents.py)."""
OWNER_PAUSE_REASON = "paused by its owner in the app"


async def paused_personas(sessions: Sessions) -> frozenset[UUID]:
    async with sessions() as session:
        return frozenset(await session.scalars(select(PersonaPauseRow.persona_id)))
