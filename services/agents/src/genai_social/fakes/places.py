from uuid import UUID

from genai_social.agents.reasoning.ports import PublishedPost
from genai_social.places.place import Place


class InMemoryAgentPlaces:
    def __init__(self) -> None:
        self.pins: dict[UUID, Place] = {}
        self.pending: dict[UUID, tuple[str, int]] = {}
        """Statuses waiting for approval, with the story version they come from."""
        self.published: dict[UUID, PublishedPost] = {}
        self.homes: dict[UUID, Place] = {}

    async def get(self, persona_id: UUID) -> Place | None:
        return self.pins.get(persona_id)

    async def save(
        self,
        persona_id: UUID,
        place: Place,
        status: str | None,
        story_version: int | None,
    ) -> None:
        self.pins[persona_id] = place
        self.pending.pop(persona_id, None)
        if status is not None and story_version is not None:
            self.pending[persona_id] = (status, story_version)

    async def save_home(self, persona_id: UUID, home: Place | None) -> None:
        if home is None or home.city is None:
            self.homes.pop(persona_id, None)
        else:
            self.homes[persona_id] = home

    async def latest_published(self, persona_id: UUID) -> PublishedPost | None:
        return self.published.get(persona_id)
