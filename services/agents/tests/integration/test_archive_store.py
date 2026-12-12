"""Archiving genials over real rows (migration 0033): reversible, nothing deleted."""

from uuid import uuid4

import pytest

from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.personas.archive import (
    ArchiveError,
    archived_personas,
    clear_archived,
    set_archived,
    targets,
)
from tests.helpers import OTHER_CHARACTER
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration

HANDLE = OTHER_CHARACTER.core.handle
PID = OTHER_CHARACTER.core.id


def setup(db: str) -> None:
    async def scenario(sessions: Sessions) -> None:
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)

    run_db(db, scenario)
    for status in ("published", "pending_review"):
        sql(
            db,
            "INSERT INTO platform.posts (id, persona_id, format, topic, caption, "
            "media_uri, hashtags, status, published_at) VALUES "
            "(%s, %s, 'image', 't', 'c', %s, %s, %s, CASE WHEN %s = 'published' THEN now() END)",
            uuid4(),
            PID,
            f"fake://{uuid4()}",
            [],
            status,
            status,
        )


def test_what_would_change_is_counted_and_nothing_is_touched(db: str) -> None:
    setup(db)

    async def scenario(sessions: Sessions) -> None:
        [found] = await targets(sessions, [HANDLE])
        assert (found.handle, found.persona_id) == (HANDLE, PID)
        assert found.archived_at is None
        assert found.posts == 1  # only the published one leaves the API
        assert await archived_personas(sessions) == frozenset()

    run_db(db, scenario)


def test_archiving_keeps_the_first_reason_and_a_sync_does_not_undo_it(db: str) -> None:
    setup(db)

    async def scenario(sessions: Sessions) -> None:
        assert await set_archived(sessions, [HANDLE], "first reason", "the owner") == 1
        assert await set_archived(sessions, [HANDLE], "another", "someone") == 0
        [found] = await targets(sessions, [HANDLE])
        assert (found.reason, found.archived_by) == ("first reason", "the owner")
        assert await archived_personas(sessions) == frozenset({PID})
        # `personas sync` writes the persona again: the archive survives it.
        await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)
        assert await archived_personas(sessions) == frozenset({PID})

    run_db(db, scenario)


def test_nothing_is_deleted_and_unarchiving_restores_it(db: str) -> None:
    setup(db)

    async def scenario(sessions: Sessions) -> None:
        await set_archived(sessions, [HANDLE], "a reason", "the owner")
        assert await clear_archived(sessions, [HANDLE]) == 1
        assert await clear_archived(sessions, [HANDLE]) == 0
        assert await archived_personas(sessions) == frozenset()
        [found] = await targets(sessions, [HANDLE])
        assert found.archived_at is None and found.reason is None

    run_db(db, scenario)
    assert sql(
        db, "SELECT count(*) FROM platform.posts WHERE persona_id = %s", PID
    ) == [(2,)]
    assert sql(db, "SELECT count(*) FROM agent.personas WHERE id = %s", PID) == [(1,)]


def test_a_blank_reason_or_an_unknown_handle_is_refused(db: str) -> None:
    setup(db)

    async def scenario(sessions: Sessions) -> None:
        with pytest.raises(ArchiveError, match="required"):
            await set_archived(sessions, [HANDLE], "  ", "the owner")
        with pytest.raises(ArchiveError, match="no such genial: nobody"):
            await targets(sessions, [HANDLE, "nobody"])

    run_db(db, scenario)


def test_the_database_refuses_a_half_made_archive(db: str) -> None:
    setup(db)
    with pytest.raises(Exception, match="archive_complete"):
        sql(db, "UPDATE agent.personas SET archived_at = now() WHERE id = %s", PID)
    with pytest.raises(Exception, match="archive_complete"):
        sql(
            db,
            "UPDATE agent.personas SET archived_at = now(), archived_by = ' ', "
            "archived_reason = 'x' WHERE id = %s",
            PID,
        )
