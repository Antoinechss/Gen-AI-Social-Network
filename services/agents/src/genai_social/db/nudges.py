"""PostgresNudges: the nudges owners paid for (`platform.genial_nudges`, written by the API).
The agents only read them and set `used_at`."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update

from genai_social.agents.reasoning.context import NudgeHint
from genai_social.db.api_tables import GenialNudgeRow
from genai_social.db.engine import Sessions


class PostgresNudges:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def unused(self, persona_id: UUID, limit: int) -> list[NudgeHint]:
        async with self._sessions() as session:
            rows = await session.execute(
                select(GenialNudgeRow.id, GenialNudgeRow.text)
                .where(
                    GenialNudgeRow.persona_id == persona_id,
                    GenialNudgeRow.used_at.is_(None),
                )
                .order_by(GenialNudgeRow.created_at, GenialNudgeRow.id)
                .limit(limit)
            )
            return [NudgeHint(id=row.id, text=row.text) for row in rows]

    async def mark_used(self, ids: Sequence[UUID], now: datetime) -> None:
        if not ids:
            return
        async with self._sessions.begin() as session:
            await session.execute(
                update(GenialNudgeRow)
                .where(GenialNudgeRow.id.in_(ids), GenialNudgeRow.used_at.is_(None))
                .values(used_at=now)
            )
