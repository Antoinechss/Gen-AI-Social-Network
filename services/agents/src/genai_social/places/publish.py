"""Writes a genial's pin and pending status for the map (platform.agent_places). The map
never constrains or breaks the story: every function here only logs when it fails."""

import logging

from genai_social.agents.reasoning.ports import AgentPlaces
from genai_social.agents.schemas.memory import StoryVersion
from genai_social.agents.schemas.persona import Persona
from genai_social.places.gazetteer import gazetteer
from genai_social.places.place import Place

logger = logging.getLogger(__name__)


def home_of(persona: Persona) -> Place | None:
    home = persona.core.location
    return gazetteer().resolve(home.city, home.country) if home else None


async def place_home(places: AgentPlaces, persona: Persona) -> None:
    """Put a genial that isn't on the map yet at home."""
    try:
        if await places.get(persona.core.id) is None and (home := home_of(persona)):
            await places.save(persona.core.id, home, None, None)
    except Exception:
        logger.warning("@%s isn't on the map yet", persona.core.handle, exc_info=True)


async def publish_place(
    places: AgentPlaces, persona: Persona, story: StoryVersion
) -> None:
    """The pin follows the story; a place we can't resolve keeps the last one (at first,
    home). The story's status waits for the owner's approval."""
    try:
        pid, state = persona.core.id, story.state
        last = await places.get(pid) or home_of(persona)
        found = None
        if state.place or state.place_country:
            found = gazetteer().resolve(
                state.place, state.place_country, last.country if last else None
            )
        pin = found or last
        if pin is None:
            return  # no known place at all: not on the map
        status = state.public_status
        await places.save(pid, pin, status, story.version if status else None)
    except Exception:
        logger.warning("@%s: the map isn't updated", persona.core.handle, exc_info=True)
