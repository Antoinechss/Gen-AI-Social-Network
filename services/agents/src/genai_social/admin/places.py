"""Map statuses on the Today page: a genial's line is public only once the owner has
approved it (docs/plans/world-map.md). The agents write `status_*`; only this sets
`approved_*`."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from sqlalchemy import select

from genai_social.db.agent_tables import PersonaRow, StoryStateRow
from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import AgentPlaceRow


@dataclass(frozen=True)
class WaitingStatus:
    handle: str
    display_name: str
    text: str
    version: int
    """The story version the line comes from: a decision names it, so that a line
    that changed since the page was loaded isn't approved unread."""
    written_at: datetime
    pin: str
    """Where the map shows them: a city and country, or a country."""
    story_place: str | None
    """Where the story says they are, in its own words (never public)."""
    current: str | None
    """The line the app shows now."""


class StatusChanged(Exception):
    def __init__(self) -> None:
        super().__init__("This line changed or is gone: read the new one first.")


class PlaceReview(Protocol):
    async def waiting(self) -> list[WaitingStatus]: ...

    async def decide(
        self, handle: str, version: int, text: str, approve: bool, now: datetime
    ) -> None: ...


def _pin(city: str | None, country_name: str) -> str:
    return f"{city}, {country_name}" if city else country_name


def _story_place(state: dict[str, object] | None) -> str | None:
    words = [str(v) for k in ("place", "place_country") if (v := (state or {}).get(k))]
    return ", ".join(words) or None


class PostgresPlaceReview:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def waiting(self) -> list[WaitingStatus]:
        place, story = AgentPlaceRow, StoryStateRow
        query = (
            select(place, PersonaRow.handle, PersonaRow.data, story.state)
            .join(PersonaRow, PersonaRow.id == place.persona_id)
            .outerjoin(
                story,
                (story.persona_id == place.persona_id)
                & (story.version == place.status_story_version),
            )
            .where(place.status_text.is_not(None))
            .order_by(place.status_written_at, PersonaRow.handle)
        )
        async with self._sessions() as session:
            rows = (await session.execute(query)).all()
        return [
            WaitingStatus(
                handle=handle,
                display_name=data["core"]["display_name"],
                text=row.status_text,
                version=row.status_story_version,
                written_at=row.status_written_at,
                pin=_pin(row.city, row.country_name),
                story_place=_story_place(state),
                current=row.approved_text,
            )
            for row, handle, data, state in rows
        ]

    async def decide(
        self, handle: str, version: int, text: str, approve: bool, now: datetime
    ) -> None:
        query = (
            select(AgentPlaceRow)
            .join(PersonaRow, PersonaRow.id == AgentPlaceRow.persona_id)
            .where(PersonaRow.handle == handle)
            .with_for_update(of=AgentPlaceRow)
        )
        async with self._sessions.begin() as session:
            row = await session.scalar(query)
            if (
                row is None
                or row.status_text != text
                or row.status_story_version != version
            ):
                raise StatusChanged
            if approve:
                row.approved_text = row.status_text
                row.approved_story_version = row.status_story_version
                row.approved_at = now
            row.status_text = None
            row.status_story_version = None
            row.status_written_at = None
