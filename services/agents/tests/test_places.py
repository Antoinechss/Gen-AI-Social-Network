"""The map of genials: places, status lines and what the daily story update publishes
(docs/plans/world-map.md)."""

import asyncio
import logging
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from genai_social.agents.reasoning.ports import PublishedPost
from genai_social.agents.schemas.memory import (
    NewEvent,
    StoryState,
    StoryUpdate,
    StoryVersion,
)
from genai_social.agents.schemas.persona import HomeLocation, Persona
from genai_social.agents.workflows.models import UpdateStoryInput
from genai_social.agents.workflows.reflection_activities import ReflectionActivities
from genai_social.fakes.places import InMemoryAgentPlaces
from genai_social.fakes.story import InMemoryStoryStore
from genai_social.places.gazetteer import gazetteer
from genai_social.places.place import Place
from genai_social.places.publish import (
    home_if_lost,
    home_of,
    place_home,
    publish_place,
    save_home,
)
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


@pytest.mark.parametrize(
    ("place", "city", "country"),
    [
        # What the first real spawn's form said, and how the app's search names it.
        ("New York city", "New York City", "US"),
        ("New York City", "New York City", "US"),
        ("new york", "New York City", "US"),
        ("New York, United States", "New York City", "US"),
        ("New York, NY", "New York City", "US"),
        ("NYC", "New York City", "US"),
        ("nyc ", "New York City", "US"),
        ("Big Apple", "New York City", "US"),
        # Accents, case and punctuation.
        ("Paris", "Paris", "FR"),
        ("PARIS, france", "Paris", "FR"),
        ("São Paulo", "São Paulo", "BR"),
        ("sao paulo", "São Paulo", "BR"),
        ("SAO  PAULO", "São Paulo", "BR"),
        ("Zurich", "Zürich", "CH"),
        # Nicknames and abbreviations GeoNames knows a big city by.
        ("Rio", "Rio de Janeiro", "BR"),
        ("Rio, Brazil", "Rio de Janeiro", "BR"),
        ("LA", "Los Angeles", "US"),
        ("L.A.", "Los Angeles", "US"),
        ("SF", "San Francisco", "US"),
        ("Frisco", "San Francisco", "US"),
        ("Bombay", "Mumbai", "IN"),
        # "City" is optional on both sides; a real name with it stays itself.
        ("Kansas City", "Kansas City", "US"),
        ("Mexico City", "Mexico City", "MX"),
        ("Tokyo city", "Tokyo", "JP"),
        ("Ho Chi Minh", "Ho Chi Minh City", "VN"),
    ],
)
def test_a_city_is_found_however_it_is_written(
    place: str, city: str, country: str
) -> None:
    found = gazetteer().resolve(place)
    assert found is not None and (found.city, found.country) == (city, country)


def test_a_lone_two_letter_word_is_a_city_not_a_country_code() -> None:
    assert gazetteer().resolve("LA").country == "US"  # type: ignore[union-attr]
    assert gazetteer().resolve("la", "Laos") is not None
    laos = gazetteer().resolve(None, "LA")  # the code is for the country argument
    assert laos is not None and (laos.city, laos.country) == (None, "LA")
    # A country's name is still a country, not a city of that name.
    assert gazetteer().resolve("Mexico").city is None  # type: ignore[union-attr]
    assert gazetteer().resolve("Georgia").country == "GE"  # type: ignore[union-attr]


def test_the_most_populous_city_wins_and_a_named_country_narrows_it() -> None:
    assert gazetteer().resolve("Paris").country == "FR"  # type: ignore[union-attr]
    assert gazetteer().resolve("Paris", "United States").country == "US"  # type: ignore[union-attr]
    assert gazetteer().resolve("Paris, TX") is not None


def test_every_fallback_to_a_country_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger="genai_social.places.gazetteer"):
        found = gazetteer().resolve("Zzyzx Hollow, Italy")
        assert found is not None and (found.city, found.country) == (None, "IT")
        gazetteer().resolve("Lisbon")  # a city: nothing to say
    [record] = caplog.records
    assert "Zzyzx Hollow, Italy" in record.getMessage()
    assert "the country IT is used" in record.getMessage()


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


# --- a story that names only the country keeps the city the genial is in ---


def published_at(start: Place, **story: str) -> Place:
    """The pin after one story update, from `start`."""
    places = InMemoryAgentPlaces()

    async def scenario() -> None:
        await places.save(LIVIA.core.id, start, None, None)
        state = StoryState.model_validate(story)
        version = StoryVersion(
            version=2, state=state, by="reflection", reason="r", created_at=NOW
        )
        await publish_place(places, LIVIA, version)

    asyncio.run(scenario())
    return places.pins[LIVIA.core.id]


def a_city(name: str, country: str) -> Place:
    found = gazetteer().resolve(name, country)
    assert found is not None and found.city is not None
    return found


def test_the_same_country_without_a_city_keeps_the_city_and_the_pin() -> None:
    """Elias: the story said 'United States' and the pin left New York for the country's centre."""
    home = a_city("New York City", "US")
    for story in (
        {"place": "United States", "place_country": "United States"},
        {"place_country": "USA"},
    ):
        assert published_at(home, **story) == home, story


def test_another_country_moves_the_pin_even_with_no_city() -> None:
    home = a_city("New York City", "US")
    pin = published_at(home, place="Japan", place_country="Japan")
    assert pin.country == "JP" and pin.city is None


def test_another_city_moves_the_pin() -> None:
    home = a_city("New York City", "US")
    assert published_at(home, place="Chicago", place_country="US").city == "Chicago"
    pin = published_at(home, place="Lisbon", place_country="Portugal")
    assert (pin.city, pin.country) == ("Lisbon", "PT")


def test_a_pin_on_the_country_centre_is_the_one_to_repair() -> None:
    home = home_of(LIVIA)
    assert home is not None and home.city == "Lisbon"
    centre = gazetteer().resolve("Portugal", "Portugal")
    assert centre is not None and centre.city is None
    assert home_if_lost(LIVIA, centre) == home
    assert home_if_lost(LIVIA, home) is None  # nothing lost
    assert home_if_lost(LIVIA, a_city("Porto", "PT")) is None  # a real move
    elsewhere = gazetteer().resolve("Japan", "Japan")
    assert home_if_lost(LIVIA, elsewhere) is None  # another country: it travelled
    assert home_if_lost(LIVIA, None) is None


def test_the_story_step_is_asked_for_a_city_whenever_there_is_one() -> None:
    _, prompt = reflect(an_update(), published=False)
    assert "place is that CITY" in prompt and "never only its country" in prompt
    assert "never only its country" in StoryUpdate.model_fields["place"].description  # type: ignore[operator]


# --- the home city, for the leaderboard's city tab (ADR 0079) ---


def test_a_story_update_keeps_the_home_city_wherever_the_pin_goes() -> None:
    fakes, _ = reflect(an_update(place="Porto"), published=False)
    places = fakes.deps.places
    assert isinstance(places, InMemoryAgentPlaces)
    assert places.pins[LIVIA.core.id].city == "Porto"
    assert places.homes[LIVIA.core.id] == home_of(LIVIA)


def test_a_home_that_is_only_a_country_has_no_home_city() -> None:
    core = LIVIA.core.model_copy(
        update={"location": HomeLocation(city="a hut in the hills", country="PT")}
    )
    nowhere = LIVIA.model_copy(update={"core": core})
    places = InMemoryAgentPlaces()
    places.homes[LIVIA.core.id] = a_city("Lisbon", "PT")  # an older home
    asyncio.run(save_home(places, nowhere))
    assert places.homes == {}


def test_a_home_city_that_cant_be_saved_only_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class Broken(InMemoryAgentPlaces):
        async def save_home(self, persona_id: UUID, home: Place | None) -> None:
            raise RuntimeError("down")

    places = Broken()
    asyncio.run(place_home(places, LIVIA))
    assert places.pins[LIVIA.core.id] == home_of(LIVIA)  # the pin is still placed
    assert "home city not saved" in caplog.text
