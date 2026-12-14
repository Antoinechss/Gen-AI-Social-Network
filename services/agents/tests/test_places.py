"""The map of genials: places, status lines and what the daily story update publishes
(docs/plans/world-map.md)."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from genai_social.agents.reasoning.ports import PublishedPost
from genai_social.agents.schemas.memory import NewEvent, StoryUpdate
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.models import UpdateStoryInput
from genai_social.agents.workflows.reflection_activities import ReflectionActivities
from genai_social.fakes.places import InMemoryAgentPlaces
from genai_social.fakes.story import InMemoryStoryStore
from genai_social.places.gazetteer import gazetteer
from genai_social.places.publish import home_of, place_home
from genai_social.places.status import checked_status
from tests.fakes import FakeDeps
from tests.helpers import setup

PERSONAS = Path(__file__).resolve().parent / "fixtures" / "personas"
HOMES = {
    "livia_explores": ("Lisbon", "PT"),
    "mike_bali_surf": ("Uluwatu", "ID"),
    "marcus_lim": ("Milan", "IT"),
    "noah_mensah": ("Bordeaux", "FR"),
    "freddy_onset": ("Los Angeles", "US"),
}
NOW = datetime(2026, 12, 4, 6, tzinfo=UTC)


def genial(handle: str) -> Persona:
    return Persona.model_validate_json((PERSONAS / f"{handle}.json").read_bytes())


LIVIA = genial("livia_explores")


@pytest.mark.parametrize("handle", HOMES)
def test_every_genial_has_its_home_on_the_map(handle: str) -> None:
    home = home_of(genial(handle))
    assert home is not None and (home.city, home.country) == HOMES[handle]
    assert (home.latitude, home.longitude) == (
        round(home.latitude, 1),
        round(home.longitude, 1),
    )


@pytest.mark.parametrize(
    ("place", "country", "current", "expected"),
    [
        ("Porto", None, "PT", ("Porto", "PT")),
        ("Los Angeles", None, "US", ("Los Angeles", "US")),
        ("Los Angeles", "Spain", "US", ("Los Angeles", "ES")),
        ("Los Angeles", None, None, ("Los Angeles", "US")),  # the most populous
        ("uluwatu, Indonesia", None, None, ("Uluwatu", "ID")),
        ("Zürich", None, None, ("Zürich", "CH")),
        ("the Moon Base Cafe", "Italy", None, (None, "IT")),
        ("a hut in the hills", "UK", None, (None, "GB")),
        (None, "France", "PT", (None, "FR")),
        ("Mexico", None, None, (None, "MX")),
    ],
)
def test_a_place_becomes_one_of_ours(
    place: str | None,
    country: str | None,
    current: str | None,
    expected: tuple[str | None, str],
) -> None:
    found = gazetteer().resolve(place, country, current)
    assert found is not None and (found.city, found.country) == expected


@pytest.mark.parametrize("place", [None, "", "Zzyzx Hollow", "behind the bakery"])
def test_an_unknown_place_resolves_to_nothing(place: str | None) -> None:
    assert gazetteer().resolve(place, "Narnia", "PT") is None


@pytest.mark.parametrize(
    "line",
    [
        "",
        "x" * 91,
        "see www.example.com",
        "read https://example.com",
        "thanks @someone",
        "call 06 12 34 56 78",
        "flat 75011",
    ],
)
def test_a_status_that_may_not_be_shown_is_left_out(line: str) -> None:
    assert checked_status(line) is None


def test_a_status_keeps_years_and_counts() -> None:
    assert checked_status("  Packing  for 2026,\n4 days ") == "Packing for 2026, 4 days"


def reflect(update: StoryUpdate, *, published: bool) -> tuple[FakeDeps, str]:
    """One daily story update for Livia: the fakes, and the prompt it was given."""
    fakes = setup(LIVIA, update)
    story, places = InMemoryStoryStore(), InMemoryAgentPlaces()
    fakes.deps = replace(fakes.deps, story=story, places=places)

    async def scenario() -> None:
        await place_home(places, LIVIA)
        if published:
            post = PublishedPost(uuid4(), "The bag and I are negotiating.")
            places.published[LIVIA.core.id] = post
            event = NewEvent(
                kind="post_published",
                text="Published a post",
                at=NOW,
                key=f"published:{post.post_id}",
            )
            await story.add_event(LIVIA.core.id, event)
        activities = ReflectionActivities(fakes.deps)
        await activities.update_story(UpdateStoryInput(persona=LIVIA, at=NOW))

    asyncio.run(scenario())
    return fakes, fakes.llm.prompts(StoryUpdate)[0]


def an_update(**fields: str) -> StoryUpdate:
    return StoryUpdate.model_validate({"outline": [{"idea": "Next"}]} | fields)


def test_the_story_moves_the_pin_and_asks_for_the_status() -> None:
    update = an_update(place="Porto", public_status="Negotiating with my daypack")
    fakes, prompt = reflect(update, published=True)
    places = fakes.deps.places
    assert isinstance(places, InMemoryAgentPlaces)
    assert places.pins[LIVIA.core.id].city == "Porto"
    assert places.pending[LIVIA.core.id] == ("Negotiating with my daypack", 1)
    assert '"The bag and I are negotiating."' in prompt
    story = fakes.deps.story
    assert story is not None
    version = asyncio.run(story.story_state(LIVIA.core.id))
    assert version is not None and version.state.place == "Porto"
    assert len(version.sources) == 1  # the post's memory: taken down, it goes stale


def test_without_a_published_post_there_is_no_status() -> None:
    fakes, prompt = reflect(an_update(public_status="Soon in Rome"), published=False)
    places = fakes.deps.places
    assert isinstance(places, InMemoryAgentPlaces)
    assert places.pending == {} and "public_status must be null" in prompt
    assert places.pins[LIVIA.core.id].city == "Lisbon"


def test_a_place_nobody_knows_keeps_the_last_pin_and_the_story() -> None:
    fakes, _ = reflect(an_update(place="The Lantern Quarter"), published=False)
    places, story = fakes.deps.places, fakes.deps.story
    assert isinstance(places, InMemoryAgentPlaces) and story is not None
    assert places.pins[LIVIA.core.id].city == "Lisbon"
    version = asyncio.run(story.story_state(LIVIA.core.id))
    assert version is not None and version.state.place == "The Lantern Quarter"
