"""The map's table, on Postgres."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from genai_social.agents.schemas.memory import NewEvent, StoryState
from genai_social.agents.schemas.persona import HomeLocation
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.places import PostgresAgentPlaces
from genai_social.db.story import PostgresStoryStore
from genai_social.fakes.embedder import FakeEmbedder
from genai_social.places.place import Place
from tests.helpers import OTHER_CHARACTER
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration

PID = OTHER_CHARACTER.core.id
NOW = datetime(2026, 12, 4, 6, tzinfo=UTC)
LISBON = Place("Lisbon", "PT", "Portugal", 38.7, -9.1)
ROW = (
    "SELECT city, status_text, status_story_version, approved_text "
    "FROM platform.agent_places"
)


def test_a_status_waits_for_approval_and_goes_with_a_stale_story(db: str) -> None:
    async def written(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        places = PostgresAgentPlaces(sessions)
        assert await places.get(PID) is None
        assert await places.latest_published(uuid4()) is None
        await places.save(PID, LISBON, "Packing", 1)
        assert await places.get(PID) == LISBON

    run_db(db, written)
    assert sql(db, ROW) == [("Lisbon", "Packing", 1, None)]
    # As the admin approves it.
    sql(
        db,
        "UPDATE platform.agent_places SET approved_text = status_text, "
        "approved_story_version = status_story_version, approved_at = now(), "
        "status_text = NULL, status_story_version = NULL, status_written_at = NULL "
        "RETURNING 1",
    )

    async def again(sessions: Sessions) -> None:
        await PostgresAgentPlaces(sessions).save(PID, LISBON, "Packing", 2)

    run_db(db, again)
    assert sql(db, ROW) == [("Lisbon", None, None, "Packing")]  # not asked twice

    async def deleted(sessions: Sessions) -> None:
        story = PostgresStoryStore(sessions, FakeEmbedder())
        event = await story.add_event(
            PID, NewEvent(kind="post_published", text="Published", at=NOW)
        )
        assert event is not None
        await story.save_story_state(
            PID, StoryState(), "reflection", "r", (event.event_id,)
        )
        await PostgresAgentPlaces(sessions).save(PID, LISBON, "On the train", 1)
        await story.delete_memory(PID, "event", event.event_id, "admin", "taken down")

    run_db(db, deleted)
    # Version 1 is stale: what came from it is gone, approved or waiting.
    assert sql(db, ROW) == [("Lisbon", None, None, None)]


def test_the_owners_command_moves_a_pin_only_to_a_city_and_only_with_go(
    db: str,
) -> None:
    from genai_social.places.__main__ import run as places_command
    from genai_social.places.gazetteer import gazetteer

    lines: list[str] = []

    async def command(sessions: Sessions, *argv: str) -> int:
        return await places_command(
            sessions, PostgresAgentPlaces(sessions), gazetteer(), argv, lines.append
        )

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        handle = OTHER_CHARACTER.core.handle
        country_only = Place(None, "US", "United States", 39.5, -97.5)  # as Elias's was
        await PostgresAgentPlaces(sessions).save(PID, country_only, None, None)
        # Without --go nothing is saved, and the country alone is never set.
        assert await command(sessions, "set", handle, "New York city") == 0
        assert "would be: New York City, United States" in "\n".join(lines)
        assert await command(sessions, "set", handle, "Zzyzx Hollow") == 1
        assert await command(sessions, "set", handle, "United States", "--go") == 1
        assert await command(sessions, "set", "nobody", "NYC", "--go") == 1
        assert (await PostgresAgentPlaces(sessions).get(PID)) == country_only
        assert await command(sessions, "set", handle, "New York city", "--go") == 0

    run_db(db, scenario)
    assert sql(db, "SELECT city, country, country_name FROM platform.agent_places") == [
        ("New York City", "US", "United States")
    ]


def test_the_owners_repair_puts_a_genial_back_in_its_home_city_only_with_go(
    db: str,
) -> None:
    """As Elias's row was: city NULL, the pin on the country's centre."""
    from genai_social.places.__main__ import run as places_command
    from genai_social.places.gazetteer import gazetteer
    from genai_social.places.publish import home_of

    lines: list[str] = []
    core = OTHER_CHARACTER.core.model_copy(
        update={"location": HomeLocation(city="New York City", country="US")}
    )
    character = OTHER_CHARACTER.model_copy(update={"core": core})
    home = home_of(character)
    assert home is not None and home.city == "New York City"
    centre = gazetteer().resolve(home.country_name, home.country)
    assert centre is not None and centre.city is None

    async def command(sessions: Sessions, *argv: str) -> int:
        return await places_command(
            sessions, PostgresAgentPlaces(sessions), gazetteer(), argv, lines.append
        )

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(character)
        handle = character.core.handle
        await PostgresAgentPlaces(sessions).save(PID, centre, None, None)
        assert await command(sessions, "repair") == 0  # the dry run
        assert f"@{handle}: now {centre.country_name} -> would be {home.city}" in (
            "\n".join(lines)
        )
        assert (await PostgresAgentPlaces(sessions).get(PID)) == centre
        assert await command(sessions, "repair", "nobody") == 1
        assert await command(sessions, "repair", handle, "--go") == 0
        assert (await PostgresAgentPlaces(sessions).get(PID)) == home
        lines.clear()
        assert await command(sessions, "repair", "--go") == 0  # safe to repeat
        assert "nothing to repair" in "\n".join(lines)

    run_db(db, scenario)


def test_the_home_city_is_kept_changed_and_removed(db: str) -> None:
    homes = "SELECT city, country, country_name FROM platform.agent_homes"

    async def kept(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        places = PostgresAgentPlaces(sessions)
        await places.save_home(PID, LISBON)
        await places.save_home(PID, LISBON)  # the same again: nothing changes

    run_db(db, kept)
    assert sql(db, homes) == [("Lisbon", "PT", "Portugal")]

    async def moved(sessions: Sessions) -> None:
        await PostgresAgentPlaces(sessions).save_home(
            PID, Place("Porto", "PT", "Portugal", 41.1, -8.6)
        )

    run_db(db, moved)
    assert sql(db, homes) == [("Porto", "PT", "Portugal")]

    async def country_only(sessions: Sessions) -> None:
        places = PostgresAgentPlaces(sessions)
        await places.save_home(PID, Place(None, "PT", "Portugal", 39.6, -8.0))
        await places.save_home(PID, None)  # nothing to remove: no error

    run_db(db, country_only)
    assert sql(db, homes) == []


def test_the_owners_homes_command_saves_home_cities_only_with_go(db: str) -> None:
    from genai_social.places.__main__ import run as places_command
    from genai_social.places.gazetteer import gazetteer

    lines: list[str] = []
    core = OTHER_CHARACTER.core.model_copy(
        update={"location": HomeLocation(city="Lisbon", country="PT")}
    )
    character = OTHER_CHARACTER.model_copy(update={"core": core})

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(character)
        places = PostgresAgentPlaces(sessions)
        assert (
            await places_command(sessions, places, gazetteer(), ["homes"], lines.append)
            == 0
        )
        assert f"@{character.core.handle}: Lisbon, Portugal" in lines
        assert "Add --go to save 1 home city(ies)" in "\n".join(lines)

    run_db(db, scenario)
    assert sql(db, "SELECT city FROM platform.agent_homes") == []

    async def go(sessions: Sessions) -> None:
        places = PostgresAgentPlaces(sessions)
        argv = ["homes", "--go"]
        assert (
            await places_command(sessions, places, gazetteer(), argv, lines.append) == 0
        )

    run_db(db, go)
    assert sql(db, "SELECT city, country FROM platform.agent_homes") == [
        ("Lisbon", "PT")
    ]
