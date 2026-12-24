"""PostgresNudges: the nudges owners paid for (`platform.genial_nudges`, written by the API).
The agents read them and say where each has got to: `stage` while a post run holds one,
`used_at` and `post_id` once its post is published."""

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
                select(
                    GenialNudgeRow.id, GenialNudgeRow.text, GenialNudgeRow.created_at
                )
                .where(
                    GenialNudgeRow.persona_id == persona_id,
                    GenialNudgeRow.used_at.is_(None),
                )
                .order_by(GenialNudgeRow.created_at, GenialNudgeRow.id)
                .limit(limit)
            )
            return [
                NudgeHint(id=row.id, text=row.text, at=row.created_at) for row in rows
            ]

    async def take(self, persona_id: UUID, run_key: str, ids: Sequence[UUID]) -> None:
        held = (
            GenialNudgeRow.persona_id == persona_id,
            GenialNudgeRow.used_at.is_(None),
        )
        async with self._sessions.begin() as session:
            await session.execute(
                update(GenialNudgeRow)
                .where(
                    *held,
                    GenialNudgeRow.run_key == run_key,
                    GenialNudgeRow.id.not_in(ids),
                )
                .values(stage=None, run_key=None)
            )
            await session.execute(  # one this run already films stays filming
                update(GenialNudgeRow)
                .where(
                    *held,
                    GenialNudgeRow.id.in_(ids),
                    GenialNudgeRow.run_key.is_distinct_from(run_key),
                )
                .values(stage="taken", run_key=run_key)
            )

    async def filming(self, persona_id: UUID, run_key: str) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                update(GenialNudgeRow)
                .where(
                    GenialNudgeRow.persona_id == persona_id,
                    GenialNudgeRow.run_key == run_key,
                    GenialNudgeRow.used_at.is_(None),
                )
                .values(stage="filming")
            )

    async def release(self, run_key: str) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                update(GenialNudgeRow)
                .where(
                    GenialNudgeRow.run_key == run_key,
                    GenialNudgeRow.used_at.is_(None),
                )
                .values(stage=None, run_key=None)
            )

    async def mark_used(
        self, ids: Sequence[UUID], now: datetime, post_id: UUID | None = None
    ) -> None:
        if not ids:
            return
        async with self._sessions.begin() as session:
            await session.execute(
                update(GenialNudgeRow)
                .where(GenialNudgeRow.id.in_(ids), GenialNudgeRow.used_at.is_(None))
                .values(used_at=now, post_id=post_id, stage=None, run_key=None)
            )
