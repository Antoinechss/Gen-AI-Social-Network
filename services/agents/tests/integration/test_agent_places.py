"""The map's table, on Postgres."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from genai_social.agents.schemas.memory import NewEvent, StoryState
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
