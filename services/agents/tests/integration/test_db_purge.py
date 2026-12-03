"""Removed comments are erased for good after the appeal window (issue #158)."""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest

from genai_social.db.engine import Sessions
from genai_social.db.platform import APPEAL_WINDOW, PostgresPlatformClient
from tests.integration.db import run_db, sql
from tests.integration.test_admin_moderation_store import NOW, World

pytestmark = pytest.mark.integration


def removed(world: World, days_ago: int, appeal: str | None = None) -> UUID:
    user = world.user(f"u_{uuid4().hex[:10]}")
    comment = world.comment(user, "Something nasty", hidden=True)
    at = NOW - timedelta(days=days_ago)
    sql(
        world.db,
        "UPDATE platform.comments SET removed_at = %s, hidden_at = %s WHERE id = %s",
        at,
        at,
        comment,
    )
    sql(
        world.db,
        "INSERT INTO platform.restrictions (id, user_id, kind, reason, comment_id, "
        "created_at, appeal_status, appeal_text, appealed_at, appeal_decided_at) "
        "VALUES (%s, %s, 'comment_hidden', 'r', %s, %s, %s, %s, %s, %s)",
        uuid4(),
        user,
        comment,
        at,
        appeal,
        "please" if appeal else None,
        at if appeal else None,
        NOW if appeal == "rejected" else None,
    )
    return comment


def test_only_comments_past_the_window_with_no_waiting_appeal_are_erased(
    db: str,
) -> None:
    world = World(db)
    days = APPEAL_WINDOW.days
    old = removed(world, days + 1)
    rejected = removed(world, days + 1, "rejected")
    waiting = removed(world, days + 1, "open")
    recent = removed(world, days - 1)
    hidden = world.comment(world.user("only_hidden"), "Reported", hidden=True)

    async def scenario(sessions: Sessions) -> None:
        platform = PostgresPlatformClient(sessions)
        assert await platform.purge_removed_comments(NOW) == 2
        assert await platform.purge_removed_comments(NOW) == 0

    run_db(db, scenario)
    texts = {
        row[0]: row[1] for row in sql(db, "SELECT id, text FROM platform.comments")
    }
    assert (texts[old], texts[rejected]) == ("", "")
    assert texts[waiting] == texts[recent] == "Something nasty"
    assert texts[hidden] == "Reported"
    assert sql(
        db,
        "SELECT count(*) FROM platform.comments WHERE deleted_at IS NOT NULL "
        "AND user_id IS NULL",
    ) == [(2,)]
    # What was done, and why, stays.
    assert sql(db, "SELECT count(*) FROM platform.restrictions") == [(4,)]
