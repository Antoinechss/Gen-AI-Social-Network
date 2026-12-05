"""What "Coming up" reads, over real rows."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from genai_social.admin.upcoming import Planning, PostgresUpcomingStore, VideoDay
from genai_social.agents.reasoning.storyline import seed_state
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.story import PostgresStoryStore
from genai_social.fakes.embedder import FakeEmbedder
from tests.factories import renamed
from tests.helpers import OTHER_CHARACTER, THIRD_CHARACTER
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 2, 12, tzinfo=UTC)  # a Wednesday
OTHER = renamed(THIRD_CHARACTER, "other", id=uuid4())
PID, OID = OTHER_CHARACTER.core.id, OTHER.core.id


def read(db: str) -> tuple[dict[str, Planning], set[VideoDay]]:
    async def scenario(sessions: Sessions):  # type: ignore[no-untyped-def]
        return await PostgresUpcomingStore(sessions).planning(NOW)

    genials, days = run_db(db, scenario)
    return {g.handle: g for g in genials}, set(days)


def test_it_reads_each_genials_story_posts_pause_and_video_days(db: str) -> None:
    first = seed_state(OTHER_CHARACTER, NOW.date())
    latest = first.model_copy(update={"outline": first.outline[1:]})

    async def setup(sessions: Sessions) -> None:
        for persona in (OTHER_CHARACTER, OTHER):
            await PostgresPersonaRepository(sessions).upsert(persona)
        story = PostgresStoryStore(sessions, FakeEmbedder())
        await story.save_story_state(PID, first, "test", "seed")
        await story.save_story_state(PID, latest, "test", "one idea posted")

    run_db(db, setup)
    for status in ("pending_review", "rejected"):
        sql(
            db,
            "INSERT INTO platform.posts (id, persona_id, format, topic, caption, "
            "media_uri, hashtags, status, created_at) VALUES "
            "(%s, %s, 'image', 't', 'c', %s, %s, %s, %s)",
            uuid4(),
            PID,
            f"fake://{uuid4()}",
            [],
            status,
            NOW,
        )
    sql(
        db,
        "INSERT INTO agent.persona_pauses (persona_id, reason, paused_by, paused_at) "
        "VALUES (%s, 'r', 'admin', %s)",
        OID,
        NOW,
    )
    for day in (NOW - timedelta(days=2), NOW - timedelta(days=3)):  # Monday, Sunday
        sql(
            db,
            "INSERT INTO agent.video_days (day, persona_id) VALUES (%s, %s)",
            day.date(),
            PID,
        )

    genials, days = read(db)
    mine = genials[OTHER_CHARACTER.core.handle]
    assert mine.display_name == OTHER_CHARACTER.core.display_name
    assert mine.story == latest and not mine.story_stale
    assert (mine.submitted_posts, mine.waiting_for_review) == (2, True)
    assert mine.starter_ideas == tuple(
        str(i) for i in OTHER_CHARACTER.core.starter_post_ideas
    )
    assert not mine.admin_paused
    other = genials["other"]
    assert other.admin_paused and other.story is None
    assert (other.submitted_posts, other.waiting_for_review) == (0, False)
    assert days == {VideoDay(PID, (NOW - timedelta(days=2)).date())}

    sql(db, "UPDATE agent.story_states SET stale = true WHERE persona_id = %s", PID)
    mine = read(db)[0][OTHER_CHARACTER.core.handle]
    assert mine.story is None and mine.story_stale
