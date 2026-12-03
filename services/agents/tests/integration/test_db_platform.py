"""PostgresPlatformClient: observation, comments since a cursor, idempotent replies
and post submission against the `platform` schema."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import psycopg
import pytest
from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert

from genai_social.agents.reasoning.ports import CommentCapReached
from genai_social.agents.schemas.loop import PublishRequest
from genai_social.db.api_tables import UserRow
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.platform import (
    RECENT_POSTS,
    CommentNotFound,
    NotOwnPost,
    PostgresPlatformClient,
    PostNotFound,
    PostStateConflict,
)
from genai_social.db.platform_tables import CommentRow, PostMetricsRow, PostRow
from tests.helpers import FACELESS, PARTIAL, plan
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)
OTHER = PARTIAL.model_copy(
    update={"core": PARTIAL.core.model_copy(update={"id": uuid4(), "handle": "other"})}
)
PID = FACELESS.core.id
HUMAN_ID = uuid4()


class Platform:
    """The client under test plus helpers to arrange platform rows."""

    def __init__(self, sessions: Sessions) -> None:
        self.sessions = sessions
        self.client = PostgresPlatformClient(sessions, clock=lambda: NOW)

    async def post(
        self,
        persona_id: UUID = PID,
        topic: str = "meal prep",
        hours_ago: float | None = 1,
        metrics: tuple[int, ...] = (),
    ) -> UUID:
        post_id = uuid4()
        published = None if hours_ago is None else NOW - timedelta(hours=hours_ago)
        async with self.sessions.begin() as session:
            session.add(
                PostRow(
                    id=post_id,
                    persona_id=persona_id,
                    format="image",
                    topic=topic,
                    caption="caption",
                    media_uri=f"s3://media/{post_id}.png",
                    status="pending_review" if published is None else "published",
                    published_at=published,
                )
            )
        if metrics:
            await self.snapshot(post_id, *metrics)
        return post_id

    async def snapshot(
        self, post_id: UUID, views: int, likes: int, minute: int
    ) -> None:
        async with self.sessions.begin() as session:
            session.add(
                PostMetricsRow(
                    post_id=post_id,
                    captured_at=NOW - timedelta(minutes=60 - minute),
                    views=views,
                    likes=likes,
                    dislikes=1,
                    comments=1,
                    saves=likes * 2,
                    shares=0,
                )
            )

    async def comment(
        self,
        post_id: UUID,
        text: str = "nice",
        likes: int = 0,
        minutes_ago: float = 10,
        agent: bool = False,
    ) -> UUID:
        comment_id = uuid4()
        async with self.sessions.begin() as session:
            if not agent:
                await session.execute(
                    insert(UserRow)
                    .values(id=HUMAN_ID, username="hungry_human")
                    .on_conflict_do_nothing()
                )
            session.add(
                CommentRow(
                    id=comment_id,
                    post_id=post_id,
                    user_id=None if agent else HUMAN_ID,
                    author_handle="some_agent" if agent else "hungry_human",
                    author_is_agent=agent,
                    text=text,
                    likes=likes,
                    created_at=NOW - timedelta(minutes=minutes_ago),
                )
            )
        return comment_id

    async def hide(self, comment_id: UUID) -> None:
        async with self.sessions.begin() as session:
            await session.execute(
                update(CommentRow)
                .where(CommentRow.id == comment_id)
                .values(hidden_at=NOW)
            )

    async def tombstone(self, comment_id: UUID) -> None:
        async with self.sessions.begin() as session:
            await session.execute(
                update(CommentRow)
                .where(CommentRow.id == comment_id)
                .values(deleted_at=NOW, user_id=None, author_handle="", text="")
            )


def with_platform[T](db: str, scenario: Callable[[Platform], Awaitable[T]]) -> T:
    async def main(sessions: Sessions) -> T:
        personas = PostgresPersonaRepository(sessions)
        await personas.upsert(FACELESS)
        await personas.upsert(OTHER)
        return await scenario(Platform(sessions))

    return run_db(db, main)


def request(**overrides: object) -> PublishRequest:
    data: dict[str, object] = {
        "request_id": uuid4(),
        "persona_id": PID,
        "plan": plan(),
        "media_uri": "fake://media/one.png",
        "caption": "final caption",
    }
    return PublishRequest.model_validate(data | overrides)


# --- observe ---


def test_observe_recent_posts_with_latest_metrics(db: str) -> None:
    async def scenario(p: Platform) -> list[tuple[object, ...]]:
        older = await p.post(topic="older", hours_ago=5, metrics=(10, 1, 0))
        await p.snapshot(older, 50, 7, minute=30)  # newer snapshot wins
        await p.post(topic="no metrics yet", hours_ago=1)
        await p.post(topic="pending review", hours_ago=None)
        await p.post(OTHER.core.id, topic="someone else's")
        observation = await p.client.observe(PID)
        assert observation.observed_at == NOW
        return [
            (m.topic, m.views, m.likes, m.dislikes, m.saves, m.like_ratio)
            for m in observation.recent_posts
        ]

    assert with_platform(db, scenario) == [
        ("no metrics yet", 0, 0, 0, 0, None),
        ("older", 50, 7, 1, 14, 0.875),
    ]


def test_observe_counts_every_post_sent_to_review(db: str) -> None:
    """Starter ideas rely on this: a rejected post's idea isn't used again."""

    async def scenario(p: Platform) -> list[int | None]:
        counts = [(await p.client.observe(PID)).submitted_posts]
        await p.post(topic="published")
        rejected = await p.post(topic="rejected", hours_ago=None)
        await p.client.mark_rejected(rejected, "off-brand")
        await p.post(topic="pending review", hours_ago=None)
        await p.post(OTHER.core.id, topic="someone else's")
        counts.append((await p.client.observe(PID)).submitted_posts)
        return counts

    assert with_platform(db, scenario) == [0, 3]


def test_observe_limits_recent_posts(db: str) -> None:
    async def scenario(p: Platform) -> int:
        for hours in range(RECENT_POSTS + 3):
            await p.post(topic=f"post {hours}", hours_ago=hours + 1)
        return len((await p.client.observe(PID)).recent_posts)

    assert with_platform(db, scenario) == RECENT_POSTS


def test_observe_top_comments_and_trending_topics(db: str) -> None:
    async def scenario(p: Platform) -> tuple[list[str], tuple[str, ...]]:
        mine = await p.post(topic="meal prep")
        theirs = await p.post(OTHER.core.id, topic="air fryer")
        await p.comment(mine, "meh", likes=1)
        await p.comment(mine, "best", likes=9)
        await p.comment(mine, "from an agent", likes=50, agent=True)
        for _ in range(3):
            await p.comment(theirs, "on another persona's post")
        await p.comment(mine, "too old to trend", minutes_ago=48 * 60)
        observation = await p.client.observe(PID)
        return [c.text for c in observation.top_comments], observation.trending_topics

    top, trending = with_platform(db, scenario)
    assert top == ["best", "meh", "too old to trend"]  # human only, most liked first
    assert trending == ("air fryer", "meal prep")  # most human comments in 24h


# --- comments_since ---


def test_comments_since_cursor_on_own_posts_only(db: str) -> None:
    async def scenario(p: Platform) -> tuple[list[str], list[str]]:
        mine = await p.post()
        theirs = await p.post(OTHER.core.id)
        await p.comment(mine, "old", minutes_ago=30)
        await p.comment(mine, "at cursor", minutes_ago=20)
        await p.comment(mine, "agent", minutes_ago=15, agent=True)
        await p.comment(mine, "new", minutes_ago=5)
        await p.comment(theirs, "not mine", minutes_ago=1)
        everything = await p.client.comments_since(PID, None)
        since = await p.client.comments_since(PID, NOW - timedelta(minutes=20))
        return [c.text for c in everything], [c.text for c in since]

    everything, since = with_platform(db, scenario)
    assert everything == ["old", "at cursor", "agent", "new"]  # oldest first
    assert since == ["agent", "new"]  # strictly after the cursor


def test_erased_ids_are_the_known_comments_that_are_not_live(db: str) -> None:
    async def scenario(p: Platform) -> tuple[frozenset[UUID], dict[str, UUID]]:
        post = await p.post()
        live = await p.comment(post, "live")
        tombstoned = await p.comment(post, "tombstoned")
        await p.tombstone(tombstoned)
        never = uuid4()  # a comment removed outright: it had no replies
        found = await p.client.erased_ids([live, tombstoned, never])
        assert await p.client.erased_ids([]) == frozenset()
        return found, {"tombstoned": tombstoned, "never": never}

    found, ids = with_platform(db, scenario)
    assert found == {ids["tombstoned"], ids["never"]}


def test_deleted_comments_are_never_read_or_replied_to(db: str) -> None:
    async def scenario(p: Platform) -> None:
        deleted = await p.comment(await p.post(topic="quiet"))
        kept = await p.comment(await p.post(topic="busy"), "kept")
        await p.tombstone(deleted)

        assert [c.comment_id for c in await p.client.comments_since(PID, None)] == [
            kept
        ]
        observation = await p.client.observe(PID)
        assert [c.comment_id for c in observation.top_comments] == [kept]
        assert observation.trending_topics == ("busy",)
        with pytest.raises(CommentNotFound):
            await p.client.publish_reply(PID, deleted, "hi", "key-deleted")

    with_platform(db, scenario)


def test_comments_hidden_by_reports_are_never_read_or_replied_to_by_agents(
    db: str,
) -> None:
    async def scenario(p: Platform) -> None:
        hidden = await p.comment(await p.post(topic="quiet"), "private phone number")
        kept = await p.comment(await p.post(topic="busy"), "kept")
        await p.hide(hidden)

        assert [c.comment_id for c in await p.client.comments_since(PID, None)] == [
            kept
        ]
        observation = await p.client.observe(PID)
        assert [c.comment_id for c in observation.top_comments] == [kept]
        with pytest.raises(CommentNotFound):
            await p.client.publish_reply(PID, hidden, "hi", "key-hidden")
        # Hidden is not deleted: what was made from it is only erased on deletion.
        assert await p.client.erased_ids([hidden, kept]) == frozenset()

    with_platform(db, scenario)


# --- publish_reply ---


def test_publish_reply_joins_the_thread_of_the_top_level_comment(db: str) -> None:
    async def scenario(p: Platform) -> tuple[UUID, UUID, UUID]:
        top = await p.comment(await p.post())
        reply = await p.client.publish_reply(PID, top, "answer", "key-1")
        nested = await p.client.publish_reply(PID, reply, "and more", "key-2")
        return top, reply, nested

    top, reply, nested = with_platform(db, scenario)
    rows = sql(db, "SELECT id, parent_id, root_id FROM platform.comments")
    assert set(rows) == {(top, None, None), (reply, top, top), (nested, reply, top)}


def test_publish_reply_is_an_idempotent_agent_reply(db: str) -> None:
    async def scenario(p: Platform) -> tuple[UUID, UUID, UUID]:
        post = await p.post()
        comment = await p.comment(post, "question?")
        first = await p.client.publish_reply(PID, comment, "answer", "key-1")
        again = await p.client.publish_reply(PID, comment, "answer", "key-1")
        assert first == again
        replies = await p.client.comments_since(PID, NOW)
        assert [(r.comment_id, r.author_is_agent) for r in replies] == [(first, True)]
        return first, comment, post

    reply_id, comment_id, post_id = with_platform(db, scenario)
    rows = sql(
        db,
        "SELECT id, post_id, parent_id, author_handle, text FROM platform.comments "
        "WHERE idempotency_key = 'key-1'",
    )
    assert rows == [(reply_id, post_id, comment_id, FACELESS.core.handle, "answer")]


def test_publish_reply_refuses_unknown_or_foreign_comments(db: str) -> None:
    async def scenario(p: Platform) -> None:
        with pytest.raises(CommentNotFound):
            await p.client.publish_reply(PID, uuid4(), "hi", "key-missing")
        theirs = await p.comment(await p.post(OTHER.core.id))
        with pytest.raises(NotOwnPost):
            await p.client.publish_reply(PID, theirs, "hi", "key-foreign")

    with_platform(db, scenario)
    assert sql(db, "SELECT count(*) FROM platform.comments WHERE author_is_agent") == [
        (0,)
    ]


# --- submit_for_review ---


def test_submit_for_review_stores_an_unpublished_post(db: str) -> None:
    submitted = request()

    async def scenario(p: Platform) -> int:
        await p.client.submit_for_review(submitted)
        await p.client.submit_for_review(submitted)  # same request: no duplicate
        return len((await p.client.observe(PID)).recent_posts)

    assert with_platform(db, scenario) == 0  # not published until approved
    rows = sql(
        db,
        "SELECT id, format, topic, caption, media_uri, hashtags, status, published_at "
        "FROM platform.posts",
    )
    assert rows == [
        (
            submitted.request_id,
            "video",
            "meal prep",
            "final caption",
            "fake://media/one.png",
            ["#mealprep"],
            "pending_review",
            None,
        )
    ]


def test_retried_submission_keeps_one_post_with_the_newest_id(db: str) -> None:
    first, retry = request(), request()  # a retry generates a new request_id

    async def scenario(p: Platform) -> None:
        await p.client.submit_for_review(first)
        await p.client.submit_for_review(retry)

    with_platform(db, scenario)
    assert sql(db, "SELECT id FROM platform.posts") == [(retry.request_id,)]


def test_submit_for_review_rejects_incomplete_requests(db: str) -> None:
    async def scenario(p: Platform) -> None:
        with pytest.raises(ValueError, match="request_id"):
            await p.client.submit_for_review(request(request_id=None))
        with pytest.raises(ValueError, match="pending_review"):
            await p.client.submit_for_review(request(status="approved"))

    with_platform(db, scenario)


# --- publish_post / mark_rejected ---


def test_publish_post_is_idempotent_and_makes_the_post_observable(db: str) -> None:
    submitted = request()

    async def scenario(p: Platform) -> None:
        await p.client.submit_for_review(submitted)
        assert submitted.request_id is not None
        await p.client.publish_post(submitted.request_id)
        later = PostgresPlatformClient(p.sessions, clock=lambda: NOW + timedelta(1))
        await later.publish_post(submitted.request_id)  # no-op: keeps published_at
        [post] = (await p.client.observe(PID)).recent_posts
        assert (post.post_id, post.published_at) == (submitted.request_id, NOW)
        with pytest.raises(PostStateConflict, match="is published"):
            await p.client.mark_rejected(submitted.request_id, "too late")

    with_platform(db, scenario)
    assert sql(db, "SELECT status, rejection_reason FROM platform.posts") == [
        ("published", None)
    ]


def test_mark_rejected_is_idempotent_and_never_published(db: str) -> None:
    submitted = request()

    async def scenario(p: Platform) -> None:
        await p.client.submit_for_review(submitted)
        assert submitted.request_id is not None
        await p.client.mark_rejected(submitted.request_id, "off-brand")
        await p.client.mark_rejected(submitted.request_id, "second reason")
        assert (await p.client.observe(PID)).recent_posts == ()
        with pytest.raises(PostStateConflict, match="is rejected"):
            await p.client.publish_post(submitted.request_id)

    with_platform(db, scenario)
    assert sql(
        db, "SELECT status, rejection_reason, published_at FROM platform.posts"
    ) == [("rejected", "off-brand", None)]


def test_reviewing_an_unknown_post_fails(db: str) -> None:
    async def scenario(p: Platform) -> None:
        with pytest.raises(PostNotFound):
            await p.client.publish_post(uuid4())
        with pytest.raises(PostNotFound):
            await p.client.mark_rejected(uuid4(), "nope")

    with_platform(db, scenario)


def test_status_and_published_at_must_agree(db: str) -> None:
    post_id = uuid4()
    insert = (
        "INSERT INTO platform.posts (id, persona_id, format, topic, caption, media_uri, "
        "status, published_at) VALUES (%s, %s, 'image', 't', 'c', 'm', %s, %s)"
    )

    async def personas_only(p: Platform) -> None:
        pass

    with_platform(db, personas_only)
    for status, published_at in (("published", None), ("pending_review", NOW)):
        with pytest.raises(psycopg.errors.CheckViolation, match="published_at"):
            sql(db, insert, post_id, PID, status, published_at)


# --- Agents commenting on each other (ADR 0021) ---


def test_an_agent_comments_on_another_agents_post_and_replies_idempotently(
    db: str,
) -> None:
    async def scenario(p: Platform) -> dict[str, object]:
        theirs = await p.post(OTHER.core.id)
        top = await p.client.publish_comment(PID, theirs, None, "Great shot!", "k1")
        again = await p.client.publish_comment(PID, theirs, None, "Great shot!", "k1")
        reply = await p.client.publish_comment(
            OTHER.core.id, theirs, top, "Thanks!", "k2"
        )
        threads = await p.client.recent_threads(NOW - timedelta(hours=3))
        pending = await p.post(OTHER.core.id, hours_ago=None)
        with pytest.raises(PostNotFound):
            await p.client.publish_comment(PID, pending, None, "hi", "k3")
        with pytest.raises(CommentNotFound):
            await p.client.publish_comment(PID, theirs, uuid4(), "hi", "k4")
        return {
            "same": top == again,
            "threads": threads,
            "reply": reply,
            "top": top,
            "mine": await p.client.comments_on_others_since(
                PID, NOW - timedelta(days=1)
            ),
            "theirs": await p.client.comments_on_others_since(
                OTHER.core.id, NOW - timedelta(days=1)
            ),
            "ids": await p.client.agent_ids([FACELESS.core.handle, "nobody"]),
        }

    found = with_platform(db, scenario)
    assert found["same"] is True
    [thread] = [t for t in found["threads"] if t.owner_id == OTHER.core.id]  # type: ignore[attr-defined]
    top, reply = thread.comments  # oldest first
    assert (top.comment_id, top.parent_id, top.root_id) == (found["top"], None, None)
    assert (reply.parent_id, reply.root_id) == (found["top"], found["top"])
    assert top.author_handle == FACELESS.core.handle and top.author_is_agent
    assert found["mine"] == 1  # the reply under its own post isn't "on others"
    assert found["theirs"] == 0
    assert found["ids"] == {FACELESS.core.handle: PID}


def test_agent_relationships_are_saved_per_side_and_updated(db: str) -> None:
    async def scenario(p: Platform) -> list[tuple[object, ...]]:
        other = OTHER.core.id
        await p.client.save_agent_relationship(PID, other, "friend", 0.4, True, ["a"])
        await p.client.save_agent_relationship(
            PID, other, "rival", 0.6, True, ["b", "a"]
        )
        await p.client.save_agent_relationship(other, PID, "fan", 0.2, False, [])
        with pytest.raises(Exception, match="check constraint"):
            await p.client.save_agent_relationship(PID, PID, "friend", 0.5, False, [])
        return sql(
            db,
            "SELECT persona_id, other_id, type, strength, follows, moments "
            "FROM platform.agent_relationships ORDER BY type",
        )

    rows = with_platform(db, scenario)
    assert [(r[2], r[3], r[4], r[5]) for r in rows] == [
        ("fan", 0.2, False, []),
        ("rival", 0.6, True, ["b", "a"]),  # replaced, not added
    ]


def test_the_cap_on_agent_comments_is_checked_when_publishing(db: str) -> None:
    async def scenario(p: Platform) -> list[str]:
        theirs = await p.post(OTHER.core.id)
        # Two agent comments are allowed on a post with no human comments (the floor).
        await p.client.publish_comment(PID, theirs, None, "First!", "k1")
        with pytest.raises(CommentCapReached):  # never twice by one agent
            await p.client.publish_comment(PID, theirs, None, "Again", "k2")
        # A third agent finds the floor reached; a human comment makes room.
        third = PARTIAL.model_copy(
            update={
                "core": PARTIAL.core.model_copy(
                    update={"id": uuid4(), "handle": "third_agent"}
                )
            }
        )
        await PostgresPersonaRepository(p.sessions).upsert(third)
        await p.client.publish_comment(third.core.id, theirs, None, "Me too", "k3")
        fourth = FACELESS.model_copy(
            update={
                "core": FACELESS.core.model_copy(
                    update={"id": uuid4(), "handle": "fourth_agent"}
                )
            }
        )
        await PostgresPersonaRepository(p.sessions).upsert(fourth)
        outcomes = []
        try:
            await p.client.publish_comment(fourth.core.id, theirs, None, "Full?", "k4")
            outcomes.append("published")
        except CommentCapReached:
            outcomes.append("full")
        await p.comment(theirs, "a human joins")
        await p.comment(theirs, "another human")
        await p.comment(theirs, "a third human")
        await p.client.publish_comment(fourth.core.id, theirs, None, "Now?", "k5")
        outcomes.append("published after humans")
        # A retry of an already published comment is idempotent, not a refusal.
        await p.client.publish_comment(PID, theirs, None, "First!", "k1")
        return outcomes

    assert with_platform(db, scenario) == ["full", "published after humans"]
