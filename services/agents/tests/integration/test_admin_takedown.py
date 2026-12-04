"""Taking a published post down, over real rows (issues #157 and #82)."""

from datetime import timedelta
from uuid import uuid4

import pytest

from genai_social.admin.moderation import (
    Item,
    NotAllowed,
    PostgresModerationStore,
    ReasonRequired,
)
from genai_social.admin.takedown import Cleanup, PostgresTakedowns
from genai_social.agents.schemas.memory import NewCanonFact, NewEvent
from genai_social.db.engine import Sessions
from genai_social.db.memory import PostgresMemoryStore
from genai_social.db.public_media import PostgresPublicMediaIndex
from genai_social.db.story import PostgresStoryStore
from genai_social.fakes.embedder import FakeEmbedder
from genai_social.media.publishing import NoPublicMedia
from tests.integration.db import run_db, sql
from tests.integration.test_admin_moderation_store import NOW, PID, World

pytestmark = pytest.mark.integration


class BrokenMedia(NoPublicMedia):
    def __init__(self) -> None:
        self.broken = True
        self.withdrawn: list[str] = []

    async def withdraw(self, media_uri: str) -> None:
        if self.broken:
            raise RuntimeError("the CDN is down")
        self.withdrawn.append(media_uri)


def takedowns(
    sessions: Sessions, media: NoPublicMedia | None = None
) -> PostgresTakedowns:
    return PostgresTakedowns(
        sessions,
        media or NoPublicMedia(),
        PostgresMemoryStore(sessions, FakeEmbedder()),
        PostgresStoryStore(sessions, FakeEmbedder()),
        clock=lambda: NOW,
    )


def published_memory(world: World) -> None:
    """What the approval's hook, and a canon extraction, would have stored."""

    async def scenario(sessions: Sessions) -> None:
        story = PostgresStoryStore(sessions, FakeEmbedder())
        for source, text in ((world.post, "Owns a red bike"), (uuid4(), "Has a cat")):
            await story.add_canon(
                PID,
                NewCanonFact(kind="possession", text=text, source_post_id=source),
                "test",
            )
        await story.add_canon(PID, NewCanonFact(kind="name", text="Is Ada"), "test")
        await story.add_event(
            PID,
            NewEvent(
                kind="post_published",
                text="Published a post about bikes",
                at=NOW - timedelta(days=1),
                refs=(world.post,),
                key=f"published:{world.post}",
            ),
        )

    run_db(world.db, scenario)
    sql(
        world.db,
        "INSERT INTO agent.post_memory (post_id, persona_id, topic, status, summary) "
        "VALUES (%s, %s, 't', 'approved', 's')",
        world.post,
        PID,
    )
    sql(
        world.db,
        "INSERT INTO agent.life_events (persona_id, event, request_id) "
        "VALUES (%s, 'Rode the bike', %s)",
        PID,
        world.post,
    )


def test_a_takedown_unpublishes_logs_and_is_remembered_as_a_rejection(db: str) -> None:
    world = World(db)
    published_memory(world)
    reporter = world.user("sam")
    world.report(reporter, "post", world.post, "other")

    async def scenario(sessions: Sessions) -> None:
        service = takedowns(sessions)
        for reason in ("  Misleading.  ", "Another reason"):  # safe to repeat
            cleanup = await service.take_down(world.post, reason, "antoine")
            assert cleanup == Cleanup(files_removed=True, memory_updated=True)

    run_db(db, scenario)
    assert sql(
        db, "SELECT status, published_at, rejection_reason FROM platform.posts"
    ) == [("rejected", None, "Misleading.")]
    assert sql(
        db,
        "SELECT decided_by, action, target_type, target_id, reason "
        "FROM platform.moderation_decisions",
    ) == [("antoine", "remove", "post", world.post, "Misleading.")]
    assert sql(db, "SELECT status FROM platform.reports") == [("action_taken",)]
    # Only what was taken from this post is gone.
    assert sorted(sql(db, "SELECT text FROM agent.canon_facts")) == [
        ("Has a cat",),
        ("Is Ada",),
    ]
    events = sql(db, "SELECT kind, deleted, text FROM agent.memory_events ORDER BY key")
    assert [(kind, deleted) for kind, deleted, _ in events] == [
        ("post_published", True),
        ("post_rejected", False),
    ]
    assert events[0][2] == ""
    assert "removed by an admin" in str(events[1][2]).lower()
    assert "Misleading." in str(events[1][2])
    assert sql(db, "SELECT status FROM agent.post_memory") == [("rejected",)]
    assert sql(db, "SELECT count(*) FROM agent.life_events") == [(0,)]
    feedback = sql(db, "SELECT feedback FROM agent.review_feedback")
    assert len(feedback) == 1
    assert "Misleading." in str(feedback[0][0])


def test_a_late_record_of_the_publication_changes_nothing(db: str) -> None:
    world = World(db)

    async def scenario(sessions: Sessions) -> None:
        await takedowns(sessions).take_down(world.post, "Spam.", "antoine")
        late = await PostgresStoryStore(sessions, FakeEmbedder()).add_event(
            PID,
            NewEvent(
                kind="post_published",
                text="Published a post",
                at=NOW,
                key=f"published:{world.post}",
            ),
        )
        assert late is None

    run_db(db, scenario)
    assert sql(db, "SELECT status FROM agent.post_memory") == [("rejected",)]


def test_a_failed_clean_up_is_shown_and_finished_on_retry(db: str) -> None:
    world = World(db)
    name = f"{uuid4()}.png"
    sql(db, "UPDATE platform.posts SET media_uri = %s", f"media://{name}")
    sql(
        db,
        "INSERT INTO platform.public_media (name, aspect_ratio) VALUES (%s, '1:1')",
        name,
    )
    media = BrokenMedia()

    async def scenario(sessions: Sessions) -> None:
        service = takedowns(sessions, media)
        cleanup = await service.take_down(world.post, "Spam.", "antoine")
        assert cleanup == Cleanup(files_removed=False, memory_updated=True)
        assert cleanup.left == "public files"
        media.broken = False
        await PostgresPublicMediaIndex(sessions).remove(name)  # as the real one does
        assert (await service.take_down(world.post, "retry", "antoine")).done

    run_db(db, scenario)
    assert media.withdrawn == [f"media://{name}"]
    assert sql(db, "SELECT count(*) FROM platform.moderation_decisions") == [(1,)]


def test_only_a_published_post_can_be_taken_down_and_needs_a_reason(db: str) -> None:
    world = World(db)

    async def scenario(sessions: Sessions) -> None:
        service = takedowns(sessions)
        with pytest.raises(ReasonRequired):
            await service.take_down(world.post, "  ", "antoine")
        with pytest.raises(NotAllowed):
            await service.take_down(uuid4(), "Spam.", "antoine")
        sql(db, "UPDATE platform.posts SET status = 'rejected', published_at = NULL")
        with pytest.raises(NotAllowed):  # rejected at review: never published
            await service.take_down(world.post, "Spam.", "antoine")
        assert await service.statuses([world.post]) == {}

    run_db(db, scenario)
    assert sql(db, "SELECT count(*) FROM platform.moderation_decisions") == [(0,)]


def test_a_reported_post_can_be_taken_down_from_the_queue(db: str) -> None:
    world = World(db)
    first, second = world.user("sam"), world.user("kim")
    world.report(first, "post", world.post, "other")

    async def scenario(sessions: Sessions) -> None:
        [item] = await PostgresModerationStore(sessions).queue(NOW)
        assert isinstance(item, Item)
        assert item.actions == ("keep", "remove")
        await takedowns(sessions).take_down(world.post, "Spam.", "antoine")
        assert await PostgresModerationStore(sessions).queue(NOW) == []
        # A report that arrives afterwards can only be closed, as acted on.
        world.report(second, "post", world.post, "other")
        [item] = await PostgresModerationStore(sessions).queue(NOW)
        assert isinstance(item, Item)
        assert item.actions == ("keep",)
        await PostgresModerationStore(sessions).decide(
            "post", world.post, "keep", "Gone.", "antoine", NOW
        )

    run_db(db, scenario)
    assert sql(db, "SELECT DISTINCT status FROM platform.reports") == [
        ("action_taken",)
    ]


def test_every_image_of_a_photo_post_is_public_and_taken_down(db: str) -> None:
    world = World(db)
    names = [f"{uuid4()}.png" for _ in range(3)]
    sql(
        db,
        "UPDATE platform.posts SET format = 'image', media_uri = %s, "
        "more_media_uris = %s",
        f"media://{names[0]}",
        [f"media://{name}" for name in names[1:]],
    )
    media = BrokenMedia()
    media.broken = False

    async def scenario(sessions: Sessions) -> None:
        index = PostgresPublicMediaIndex(sessions)
        assert await index.published() >= set(names)
        assert await index.is_published(names[2])
        await takedowns(sessions, media).take_down(world.post, "Spam.", "antoine")
        assert not set(names) & await index.published()

    run_db(db, scenario)
    assert media.withdrawn == [f"media://{name}" for name in names]
