"""The moderation queue and its decisions, over real rows (issue #101)."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import psycopg
import pytest

from genai_social.admin.moderation import (
    Action,
    AlreadyDecided,
    Appeal,
    Entry,
    Item,
    ModerationError,
    NotAllowed,
    PostgresModerationStore,
    ReasonRequired,
    TargetType,
)
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.platform import PostgresPlatformClient
from tests.helpers import OTHER_CHARACTER
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 3, 12, tzinfo=UTC)
PID = OTHER_CHARACTER.core.id


class World:
    def __init__(self, db: str) -> None:
        self.db = db

        async def persona(sessions: Sessions) -> None:
            await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)

        run_db(db, persona)
        self.post = uuid4()
        sql(
            db,
            "INSERT INTO platform.posts (id, persona_id, format, topic, caption, "
            "media_uri, hashtags, status, published_at, created_at) VALUES "
            "(%s, %s, 'image', 't', 'A caption', 'fake://x', %s, 'published', %s, %s)",
            self.post,
            PID,
            [],
            NOW,
            NOW,
        )

    def user(self, name: str) -> UUID:
        user = uuid4()
        sql(
            self.db,
            "INSERT INTO platform.users (id, username) VALUES (%s, %s)",
            user,
            name,
        )
        return user

    def comment(self, user: UUID, text: str, hidden: bool = False) -> UUID:
        comment = uuid4()
        sql(
            self.db,
            "INSERT INTO platform.comments (id, post_id, user_id, author_handle, "
            "author_is_agent, text, likes, hidden_at) "
            "VALUES (%s, %s, %s, 'x', false, %s, 0, %s)",
            comment,
            self.post,
            user,
            text,
            NOW if hidden else None,
        )
        return comment

    def report(
        self, by: UUID, kind: str, target: UUID, reason: str, hours: float = 1
    ) -> None:
        sql(
            self.db,
            "INSERT INTO platform.reports (id, user_id, target_type, target_id, "
            "reason, created_at) VALUES (%s, %s, %s, %s, %s, %s)",
            uuid4(),
            by,
            kind,
            target,
            reason,
            NOW - timedelta(hours=hours),
        )

    def flag(
        self, user: UUID, target: UUID, category: str | None, would_block: bool = False
    ) -> None:
        sql(
            self.db,
            "INSERT INTO platform.moderation_items (id, target_type, target_id, "
            "user_id, tier, categories, would_block, created_at) VALUES "
            "(%s, 'comment', %s, %s, %s, %s, %s, %s)",
            uuid4(),
            target,
            user,
            "queue" if category else "pending",
            [category] if category else [],
            would_block,
            NOW - timedelta(hours=2),
        )

    def queue(self) -> list[Entry]:
        async def scenario(sessions: Sessions) -> list[Entry]:
            return await PostgresModerationStore(sessions).queue(NOW)

        return run_db(self.db, scenario)

    def decide(
        self, kind: TargetType, target: UUID, action: Action, reason: str = "Why."
    ) -> None:
        async def scenario(sessions: Sessions) -> None:
            store = PostgresModerationStore(sessions)
            await store.decide(kind, target, action, reason, "antoine", NOW)

        run_db(self.db, scenario)

    def answer(self, restriction: UUID, accept: bool) -> None:
        async def scenario(sessions: Sessions) -> None:
            store = PostgresModerationStore(sessions)
            await store.decide_appeal(restriction, accept, "Looked.", "antoine", NOW)

        run_db(self.db, scenario)

    def erased(self, *comments: UUID) -> frozenset[UUID]:
        async def scenario(sessions: Sessions) -> frozenset[UUID]:
            return await PostgresPlatformClient(sessions).erased_ids(comments)

        return run_db(self.db, scenario)

    def restrictions(self) -> list[tuple[object, ...]]:
        return sql(
            self.db,
            "SELECT kind, reason, ends_at FROM platform.restrictions ORDER BY kind",
        )


def test_one_queue_sorted_by_severity_then_age(db: str) -> None:
    world = World(db)
    author, reporter = world.user("author"), world.user("reporter")
    rude = world.comment(author, "rude")
    threat = world.comment(author, "threat")
    unjudged = world.comment(author, "unjudged")
    late = world.comment(author, "late")
    older = world.comment(author, "older rude")
    world.flag(author, rude, "harassment")
    world.report(reporter, "comment", threat, "threat_or_violence")
    world.flag(author, unjudged, None)
    world.flag(author, late, "harassment", would_block=True)
    world.report(reporter, "comment", older, "harassment", hours=30)
    entries = world.queue()
    texts = [e.text for e in entries if isinstance(e, Item)]
    assert texts == ["late", "threat", "older rude", "rude", "unjudged"]
    first = entries[1]
    assert isinstance(first, Item)
    assert first.why == ("Reported by 1 person: threat_or_violence",)
    assert (first.author, first.agent, first.post_caption) == (
        "x",
        OTHER_CHARACTER.core.handle,
        "A caption",
    )


def test_removing_a_comment_tells_the_author_why_and_erases_memory_of_it(
    db: str,
) -> None:
    world = World(db)
    author, reporter = world.user("author"), world.user("reporter")
    comment = world.comment(author, "bad", hidden=True)
    other = world.comment(author, "only hidden by reports", hidden=True)
    world.report(reporter, "comment", comment, "harassment")
    world.flag(author, comment, "harassment")
    assert world.erased(comment, other) == frozenset()  # hiding erases nothing
    world.decide("comment", comment, "remove", "  Harassment.  ")
    assert world.erased(comment, other) == {comment}  # as a deletion would
    assert world.restrictions() == [("comment_hidden", "Harassment.", None)]
    assert sql(db, "SELECT status FROM platform.reports") == [("action_taken",)]
    assert sql(db, "SELECT count(*) FROM platform.moderation_items") == [(0,)]
    assert sql(
        db,
        "SELECT decided_by, action, target_type, user_id, reason "
        "FROM platform.moderation_decisions",
    ) == [("antoine", "remove", "comment", author, "Harassment.")]
    assert world.queue() == []
    with pytest.raises(AlreadyDecided):
        world.decide("comment", comment, "keep")


def test_keeping_shows_it_again_and_restricts_nobody(db: str) -> None:
    world = World(db)
    author, reporter = world.user("author"), world.user("reporter")
    comment = world.comment(author, "fine", hidden=True)
    world.report(reporter, "comment", comment, "harassment")
    world.decide("comment", comment, "keep")
    assert sql(db, "SELECT hidden_at, removed_at FROM platform.comments") == [
        (None, None)
    ]
    assert sql(db, "SELECT status FROM platform.reports") == [("no_action",)]
    assert world.restrictions() == []
    assert sql(db, "SELECT action FROM platform.moderation_decisions") == [("keep",)]


@pytest.mark.parametrize(
    ("action", "length"), [("mute_24h", timedelta(hours=24)), ("mute_7d", timedelta(7))]
)
def test_a_mute_removes_the_comment_and_ends(
    db: str, action: Action, length: timedelta
) -> None:
    world = World(db)
    author, reporter = world.user("author"), world.user("reporter")
    comment = world.comment(author, "bad")
    world.report(reporter, "comment", comment, "harassment")
    world.decide("comment", comment, action)
    assert world.restrictions() == [
        ("comment_hidden", "Why.", None),
        ("muted", "Why.", NOW + length),
    ]
    assert world.erased(comment) == {comment}


def test_a_username_can_get_its_account_banned_but_not_removed(db: str) -> None:
    world = World(db)
    named, reporter = world.user("rude_name"), world.user("reporter")
    world.report(reporter, "username", named, "hate_or_harassment")
    with pytest.raises(NotAllowed):
        world.decide("username", named, "remove")
    assert sql(db, "SELECT status FROM platform.reports") == [("received",)]  # undone
    world.decide("username", named, "ban")
    assert world.restrictions() == [("banned", "Why.", None)]


@pytest.mark.parametrize("reason", ["", " \n\t ", "x" * 501])
def test_a_decision_needs_a_reason(db: str, reason: str) -> None:
    world = World(db)
    author, reporter = world.user("author"), world.user("reporter")
    comment = world.comment(author, "bad")
    world.report(reporter, "comment", comment, "harassment")
    with pytest.raises(ReasonRequired):
        world.decide("comment", comment, "remove", reason)
    assert world.restrictions() == []
    assert sql(db, "SELECT status FROM platform.reports") == [("received",)]


@pytest.mark.parametrize("reason", ["", " \n\t "])
def test_the_database_refuses_a_restriction_without_a_reason(
    db: str, reason: str
) -> None:
    world = World(db)
    user = world.user("author")
    with pytest.raises(psycopg.errors.CheckViolation):
        sql(
            db,
            "INSERT INTO platform.restrictions (id, user_id, kind, reason) VALUES "
            "(%s, %s, 'banned', %s)",
            uuid4(),
            user,
            reason,
        )


@pytest.mark.parametrize("accept", [True, False])
def test_an_appeal_waits_in_the_same_queue_and_is_answered(
    db: str, accept: bool
) -> None:
    world = World(db)
    author, reporter = world.user("author"), world.user("reporter")
    comment = world.comment(author, "disputed")
    world.report(reporter, "comment", comment, "harassment")
    world.decide("comment", comment, "remove")
    [(restriction,)] = sql(db, "SELECT id FROM platform.restrictions")
    assert isinstance(restriction, UUID)
    sql(
        db,
        "UPDATE platform.restrictions SET appeal_text = 'A joke.', "
        "appeal_status = 'open', appealed_at = %s",
        NOW,
    )
    [entry] = world.queue()
    assert isinstance(entry, Appeal)
    assert (entry.text, entry.comment, entry.author) == (
        "A joke.",
        "disputed",
        "author",
    )
    world.answer(restriction, accept)
    assert world.queue() == []
    [(status, lifted)] = sql(
        db, "SELECT appeal_status, lifted_at IS NOT NULL FROM platform.restrictions"
    )
    assert (status, lifted) == ("accepted" if accept else "rejected", accept)
    [(removed,)] = sql(db, "SELECT removed_at IS NOT NULL FROM platform.comments")
    assert removed is not accept
    with pytest.raises(ModerationError):
        world.answer(restriction, accept)


def test_a_comment_deleted_meanwhile_can_only_be_closed(db: str) -> None:
    world = World(db)
    reporter = world.user("reporter")
    gone = uuid4()
    world.report(reporter, "comment", gone, "harassment")
    [entry] = world.queue()
    assert isinstance(entry, Item)
    assert (entry.text, entry.actions) == (None, ("keep",))
    with pytest.raises(NotAllowed):
        world.decide("comment", gone, "remove")
    world.decide("comment", gone, "keep")
    assert world.queue() == []


def test_a_report_of_a_comment_already_removed_is_closed_as_acted_on(db: str) -> None:
    world = World(db)
    author, first, late = (world.user(n) for n in ("author", "first", "late"))
    comment = world.comment(author, "bad")
    world.report(first, "comment", comment, "harassment")
    world.decide("comment", comment, "remove")
    world.report(late, "comment", comment, "harassment")
    world.decide("comment", comment, "keep")
    assert sql(db, "SELECT DISTINCT status FROM platform.reports") == [
        ("action_taken",)
    ]
    assert world.erased(comment) == {comment}  # still removed
