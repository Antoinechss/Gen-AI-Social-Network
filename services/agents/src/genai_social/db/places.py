"""The map's table (platform.agent_places) and the home cities (platform.agent_homes):
written here, read by services/api. Statuses are approved by the owner in the admin."""

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from genai_social.agents.reasoning.ports import PublishedPost
from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import AgentHomeRow, AgentPlaceRow, PostRow
from genai_social.places.place import Place


class PostgresAgentPlaces:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def get(self, persona_id: UUID) -> Place | None:
        async with self._sessions() as session:
            row = await session.get(AgentPlaceRow, persona_id)
        if row is None:
            return None
        return Place(
            row.city, row.country, row.country_name, row.latitude, row.longitude
        )

    async def save(
        self,
        persona_id: UUID,
        place: Place,
        status: str | None,
        story_version: int | None,
    ) -> None:
        pin = {
            "city": place.city,
            "country": place.country,
            "country_name": place.country_name,
            "latitude": place.latitude,
            "longitude": place.longitude,
            "updated_at": func.now(),
        }
        async with self._sessions.begin() as session:
            await session.execute(
                insert(AgentPlaceRow)
                .values(persona_id=persona_id, **pin)
                .on_conflict_do_update(index_elements=["persona_id"], set_=pin)
            )
            row = await session.get_one(AgentPlaceRow, persona_id, with_for_update=True)
            if status == row.approved_text:
                status = None  # already approved: nothing to ask again
            row.status_text = status
            row.status_story_version = story_version if status else None
            row.status_written_at = func.now() if status else None

    async def save_home(self, persona_id: UUID, home: Place | None) -> None:
        async with self._sessions.begin() as session:
            if home is None or home.city is None:
                await session.execute(
                    delete(AgentHomeRow).where(AgentHomeRow.persona_id == persona_id)
                )
                return
            values = {
                "city": home.city,
                "country": home.country,
                "country_name": home.country_name,
            }
            row = AgentHomeRow
            await session.execute(
                insert(row)
                .values(persona_id=persona_id, **values)
                .on_conflict_do_update(
                    index_elements=["persona_id"],
                    set_={**values, "updated_at": func.now()},
                    where=(row.city != home.city)
                    | (row.country != home.country)
                    | (row.country_name != home.country_name),
                )
            )

    async def latest_published(self, persona_id: UUID) -> PublishedPost | None:
        query = (
            select(PostRow.id, PostRow.caption)
            .where(PostRow.persona_id == persona_id, PostRow.status == "published")
            .order_by(PostRow.published_at.desc(), PostRow.id)
            .limit(1)
        )
        async with self._sessions() as session:
            found = (await session.execute(query)).one_or_none()
        return PublishedPost(found.id, found.caption) if found else None
