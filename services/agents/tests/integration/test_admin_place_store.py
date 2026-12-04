"""Approving a map status, over real rows."""

from datetime import UTC, datetime

import pytest

from genai_social.admin.places import PostgresPlaceReview, StatusChanged
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.places import PostgresAgentPlaces
from genai_social.places.place import Place
from tests.helpers import OTHER_CHARACTER
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration

PID = OTHER_CHARACTER.core.id
HANDLE = OTHER_CHARACTER.core.handle
NOW = datetime(2026, 12, 4, 6, tzinfo=UTC)
LISBON = Place("Lisbon", "PT", "Portugal", 38.7, -9.1)
ROW = "SELECT status_text, approved_text, approved_story_version FROM platform.agent_places"


def test_only_the_line_that_was_read_is_approved(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        places = PostgresAgentPlaces(sessions)
        review = PostgresPlaceReview(sessions)
        await places.save(PID, LISBON, "Packing", 1)
        [waiting] = await review.waiting()
        assert (waiting.handle, waiting.pin, waiting.current) == (
            HANDLE,
            "Lisbon, Portugal",
            None,
        )

        await places.save(PID, LISBON, "On the train", 2)
        with pytest.raises(StatusChanged):
            await review.decide(HANDLE, 1, "Packing", True, NOW)
        await review.decide(HANDLE, 2, "On the train", True, NOW)
        assert await review.waiting() == []

        await places.save(PID, LISBON, "Asleep", 3)
        await review.decide(HANDLE, 3, "Asleep", False, NOW)
        with pytest.raises(StatusChanged):
            await review.decide(HANDLE, 3, "Asleep", True, NOW)

    run_db(db, scenario)
    assert sql(db, ROW) == [(None, "On the train", 2)]
