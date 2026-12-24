"""Writes a genial's pin and pending status for the map (platform.agent_places), and its
home city (platform.agent_homes). The map never constrains or breaks the story: every
function here only logs when it fails."""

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


def home_if_lost(persona: Persona, now: Place | None) -> Place | None:
    """The home city, if the pin sits only on the centre of its country (a story that named just
    the country moved it there, losing the city): the place to go back to. None: nothing to
    repair, or no home city to go back to."""
    home = home_of(persona)
    if home is None or home.city is None or now is None:
        return None
    return home if now.city is None and now.country == home.country else None


def stays_put(last: Place | None, found: Place) -> bool:
    """A story that only names the country the genial is already in (a city and a pin we have)
    changes nothing: the city stays. Another country, or any city, is a real move."""
    return (
        last is not None
        and last.city is not None
        and found.city is None
        and found.country == last.country
    )


async def save_home(places: AgentPlaces, persona: Persona) -> None:
    """Keep the genial's home city for the leaderboard's city tab (ADR 0079)."""
    try:
        await places.save_home(persona.core.id, home_of(persona))
    except Exception:
        logger.warning("@%s: home city not saved", persona.core.handle, exc_info=True)


async def place_home(places: AgentPlaces, persona: Persona) -> None:
    """Put a genial that isn't on the map yet at home, and keep its home city."""
    await save_home(places, persona)
    try:
        if await places.get(persona.core.id) is None and (home := home_of(persona)):
            await places.save(persona.core.id, home, None, None)
    except Exception:
        logger.warning("@%s isn't on the map yet", persona.core.handle, exc_info=True)


async def publish_place(
    places: AgentPlaces, persona: Persona, story: StoryVersion
) -> None:
    """The pin follows the story; a place we can't resolve keeps the last one (at first,
    home), and so does a place that is only the country the pin is already in (the city and its
    pin stay). Travelling to another city or country moves it. The story's status waits for the
    owner's approval. The home city is kept too, so every genial with a story has it."""
    await save_home(places, persona)
    try:
        pid, state = persona.core.id, story.state
        last = await places.get(pid) or home_of(persona)
        found = None
        if state.place or state.place_country:
            found = gazetteer().resolve(
                state.place, state.place_country, last.country if last else None
            )
        if found is not None and stays_put(last, found):
            found = None  # the same country with no city: still where it was
        pin = found or last
        if pin is None:
            return  # no known place at all: not on the map
        status = state.public_status
        await places.save(pid, pin, status, story.version if status else None)
    except Exception:
        logger.warning("@%s: the map isn't updated", persona.core.handle, exc_info=True)
