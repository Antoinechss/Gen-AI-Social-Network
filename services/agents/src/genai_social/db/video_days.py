"""The shared video calendar (agent.video_days, ADR 0028)."""

from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import func, select

from genai_social.agents.reasoning.storyline import VIDEOS_PER_DAY, VIDEOS_PER_WEEK
from genai_social.db.agent_tables import VideoDayRow
from genai_social.db.engine import Sessions

LOCK_KEY = 0x766964656F  # "video"


def monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


class PostgresVideoDays:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def this_week(self, persona_id: UUID, today: date) -> tuple[date, ...]:
        query = (
            select(VideoDayRow.day)
            .where(
                VideoDayRow.persona_id == persona_id,
                VideoDayRow.day >= monday(today),
                VideoDayRow.day <= today,
            )
            .order_by(VideoDayRow.day)
        )
        async with self._sessions() as session:
            return tuple(await session.scalars(query))

    async def claim(self, persona_id: UUID, today: date) -> bool:
        async with self._sessions.begin() as session:
            # Released on commit, so the next claim sees this one.
            await session.execute(select(func.pg_advisory_xact_lock(LOCK_KEY)))
            if await session.get(VideoDayRow, (today, persona_id)) is not None:
                return True
            count = select(func.count()).select_from(VideoDayRow)
            that_day = await session.scalar(count.where(VideoDayRow.day == today))
            mine = await session.scalar(
                count.where(
                    VideoDayRow.persona_id == persona_id,
                    VideoDayRow.day >= monday(today),
                    VideoDayRow.day <= today,
                )
            )
            if (that_day or 0) >= VIDEOS_PER_DAY or (mine or 0) >= VIDEOS_PER_WEEK:
                return False
            session.add(VideoDayRow(day=today, persona_id=persona_id))
            return True
