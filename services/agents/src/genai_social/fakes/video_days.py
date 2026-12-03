"""The video calendar in memory."""

from datetime import date, timedelta
from uuid import UUID

from genai_social.agents.reasoning.storyline import VIDEOS_PER_DAY, VIDEOS_PER_WEEK


class InMemoryVideoDays:
    def __init__(self) -> None:
        self.days: set[tuple[date, UUID]] = set()

    async def this_week(self, persona_id: UUID, today: date) -> tuple[date, ...]:
        start = today - timedelta(days=today.weekday())
        return tuple(
            sorted(d for d, p in self.days if p == persona_id and start <= d <= today)
        )

    async def claim(self, persona_id: UUID, today: date) -> bool:
        if (today, persona_id) in self.days:
            return True
        that_day = sum(1 for d, _ in self.days if d == today)
        mine = len(await self.this_week(persona_id, today))
        if that_day >= VIDEOS_PER_DAY or mine >= VIDEOS_PER_WEEK:
            return False
        self.days.add((today, persona_id))
        return True
