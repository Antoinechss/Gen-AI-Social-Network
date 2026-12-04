"""Deciding suggestions, over real rows."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from genai_social.admin.moderation import (
    ModerationError,
    NotAllowed,
    PostgresModerationStore,
    ReasonRequired,
)
from genai_social.admin.suggestions import PostgresSuggestionStore
from genai_social.admin.today import PostgresTodayStore
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from tests.helpers import OTHER_CHARACTER
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 4, 12, tzinfo=UTC)
HANDLE = OTHER_CHARACTER.core.handle
USER, IDEA = uuid4(), uuid4()


def seed(db: str) -> None:
    sql(
        db,
        "INSERT INTO platform.users (id, username) VALUES (%s, 'sam') RETURNING 1",
        USER,
    )
    sql(
        db,
        "INSERT INTO platform.suggestions (id, user_id, name, concept, niche, status) "
        "VALUES (%s, %s, 'Sol', 'A lighthouse keeper who bakes bread.', 'coast', "
        "'in_review') RETURNING 1",
        IDEA,
        USER,
    )
    sql(
        db,
        "INSERT INTO platform.reports (id, user_id, target_type, target_id, reason) "
        "VALUES (%s, %s, 'suggestion', %s, 'impersonation') RETURNING 1",
        uuid4(),
        USER,
        IDEA,
    )


def test_a_suggestion_goes_from_check_to_genial(db: str) -> None:
    seed(db)

    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        store = PostgresSuggestionStore(sessions)
        today = await PostgresTodayStore(sessions).today(NOW)
        assert (today.suggestions_waiting, today.reports_waiting) == (1, 0)
        assert await PostgresModerationStore(sessions).queue(NOW) == []
        [idea] = await store.ideas()
        assert idea.reports == ("impersonation",)

        async def decide(action: str, reason: str = "", checked: int = 0) -> None:
            await store.decide(IDEA, action, reason, HANDLE, checked, "admin", NOW)  # type: ignore[arg-type]

        with pytest.raises(NotAllowed):
            await decide("approve", checked=2)
        with pytest.raises(ReasonRequired):
            await decide("reject")
        with pytest.raises(ModerationError):
            await decide("spawn")  # not approved yet
        await decide("approve", checked=3)
        await decide("spawn")
        [idea] = await store.ideas()
        assert (idea.status, idea.genial, idea.reports) == ("spawned", HANDLE, ())
        assert HANDLE not in await store.genials()

    run_db(db, scenario)
    assert sql(db, "SELECT status FROM platform.reports") == [("no_action",)]
    assert sql(
        db,
        "SELECT action FROM platform.moderation_decisions ORDER BY created_at, action",
    ) == [("approve",), ("spawn",)]


def test_a_rejection_keeps_its_reason(db: str) -> None:
    seed(db)

    async def scenario(sessions: Sessions) -> None:
        await PostgresSuggestionStore(sessions).decide(
            IDEA, "reject", "Too close to a real person.", "", 0, "admin", NOW
        )

    run_db(db, scenario)
    assert sql(db, "SELECT status, rejection_reason FROM platform.suggestions") == [
        ("rejected", "Too close to a real person.")
    ]
    assert sql(db, "SELECT status FROM platform.reports") == [("action_taken",)]
