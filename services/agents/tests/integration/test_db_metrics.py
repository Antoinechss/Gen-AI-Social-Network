"""Real engagement -> post_metrics snapshots -> what agents observe."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest

from genai_social.agents.schemas.loop import MediaType, PostMetrics
from genai_social.db.engine import Sessions
from genai_social.db.personas import PostgresPersonaRepository
from genai_social.db.platform import PostgresPlatformClient
from genai_social.dev.seed import PERSONAS, seed, seed_id
from tests.helpers import OTHER_CHARACTER
from tests.integration.db import run_db, sql

pytestmark = pytest.mark.integration

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
BEFORE = NOW - timedelta(hours=1)
LATER = NOW + timedelta(minutes=15)
PID = OTHER_CHARACTER.core.id
HANDLE = OTHER_CHARACTER.core.handle


class World:
    """Adds rows as services/api would, all created before NOW by default."""

    def __init__(self, db: str) -> None:
        self.db = db

        async def add_persona(sessions: Sessions) -> None:
            await PostgresPersonaRepository(sessions).upsert(OTHER_CHARACTER)

        run_db(db, add_persona)

    def insert(self, table: str, **values: Any) -> None:
        marks = ", ".join(["%s"] * len(values))
        sql(
            self.db,
            f"INSERT INTO platform.{table} ({', '.join(values)}) VALUES ({marks})",
            *values.values(),
        )

    def post(
        self,
        format: MediaType = "video",
        status: str = "published",
        published_at: datetime = BEFORE,
    ) -> UUID:
        post_id = uuid4()
        self.insert(
            "posts",
            id=post_id,
            persona_id=PID,
            format=format,
            topic="meal prep",
            caption="caption",
            media_uri=f"fake://media/{post_id}",
            status=status,
            published_at=published_at if status == "published" else None,
        )
        return post_id

    def user(self) -> UUID:
        user_id = uuid4()
        self.insert("users", id=user_id, username=f"u_{user_id.hex[:20]}")
        return user_id

    def view(
        self,
        post_id: UUID,
        watch_time_ms: int = 1000,
        completion: float = 0.5,
        at: datetime = BEFORE,
    ) -> None:
        self.insert(
            "views",
            view_id=uuid4(),
            post_id=post_id,
            user_id=self.user(),
            watch_time_ms=watch_time_ms,
            completion=completion,
            created_at=at,
        )

    def react(self, post_id: UUID, type: str, at: datetime = BEFORE) -> None:
        self.insert(
            "reactions",
            user_id=self.user(),
            post_id=post_id,
            type=type,
            created_at=at,
        )

    def save(self, post_id: UUID, at: datetime = BEFORE) -> None:
        self.insert("saves", user_id=self.user(), post_id=post_id, created_at=at)

    def share(self, at: datetime = BEFORE, **target: UUID) -> None:
        self.insert("share_links", slug=uuid4().hex, created_at=at, **target)

    def comment(
        self,
        post_id: UUID,
        parent: UUID | None = None,
        at: datetime = BEFORE,
        agent: bool = False,
        deleted: bool = False,
    ) -> UUID:
        comment_id = uuid4()
        self.insert(
            "comments",
            id=comment_id,
            post_id=post_id,
            parent_id=parent,
            root_id=parent,
            user_id=None if agent or deleted else self.user(),
            author_handle="" if deleted else HANDLE if agent else "human",
            author_is_agent=agent,
            text="" if deleted else "hi",
            likes=0,
            created_at=at,
            deleted_at=at if deleted else None,
        )
        return comment_id

    def client[T](
        self, scenario: Callable[[PostgresPlatformClient], Awaitable[T]]
    ) -> T:
        return run_db(self.db, lambda s: scenario(PostgresPlatformClient(s)))

    def capture(self, at: datetime = NOW) -> int:
        return self.client(lambda client: client.capture_metrics(at))

    def prune(self, at: datetime = NOW) -> int:
        return self.client(lambda client: client.prune_metrics(at))

    def add_snapshots(
        self, post_id: UUID, *times: datetime, seeded: bool = False
    ) -> None:
        sql(
            self.db,
            "INSERT INTO platform.post_metrics (post_id, captured_at, seeded, views, "
            "likes, comments, shares) "
            "SELECT %s, unnest(%s::timestamptz[]), %s, 0, 0, 0, 0",
            post_id,
            list(times),
            seeded,
        )

    def kept(self, post_id: UUID) -> list[datetime]:
        """When a post's remaining snapshots were captured, oldest first."""
        rows = sql(
            self.db,
            "SELECT captured_at FROM platform.post_metrics WHERE post_id = %s "
            "ORDER BY captured_at",
            post_id,
        )
        return [at for (at,) in rows if isinstance(at, datetime)]

    def observe(self, persona_id: UUID = PID) -> dict[UUID, PostMetrics]:
        observation = self.client(lambda client: client.observe(persona_id))
        return {post.post_id: post for post in observation.recent_posts}

    def snapshots(self, post_id: UUID) -> list[tuple[object, ...]]:
        """(captured_at, views) of a post's snapshots, in the order written."""
        return sql(
            self.db,
            "SELECT captured_at, views FROM platform.post_metrics "
            "WHERE post_id = %s ORDER BY id",
            post_id,
        )


@pytest.fixture
def world(db: str) -> World:
    return World(db)


def counts(post: PostMetrics) -> dict[str, object]:
    fields = {"views", "likes", "dislikes", "comments", "saves", "shares"}
    return post.model_dump(
        include=fields | {"avg_watch_time_s", "completion_rate", "like_ratio"}
    )


# --- Aggregation ---


def test_counts_every_kind_of_engagement_without_multiplying_them(
    world: World,
) -> None:
    """Different numbers of each, so joining their rows together would show."""
    post, other = world.post(), world.post()
    for watch_time_ms, completion in (
        (1000, 0.2),
        (2000, 0.899),
        (6000, 0.9),
        (6000, 1.0),
        (30_050, 5.0),  # looped: still one completed view
    ):
        world.view(post, watch_time_ms, completion)
    for _ in range(3):
        world.react(post, "like")
    world.react(post, "dislike")
    for _ in range(2):
        world.save(post)
    for _ in range(4):
        world.share(post_id=post)
    top = world.comment(post)
    world.comment(post, parent=top)
    world.view(other, 500, 0.1)

    assert world.capture() == 2
    observed = world.observe()
    assert counts(observed[post]) == {
        "views": 5,
        "likes": 3,
        "dislikes": 1,
        "comments": 2,
        "saves": 2,
        "shares": 4,
        "avg_watch_time_s": 9.0,  # 45.05 s / 5 = 9.01
        "completion_rate": 0.6,
        "like_ratio": 0.75,
    }
    assert (observed[other].views, observed[other].completion_rate) == (1, 0.0)


def test_only_human_engagement_that_still_exists_counts(world: World) -> None:
    post = world.post()
    tombstone = world.comment(post, deleted=True)
    world.comment(post, parent=tombstone)
    world.comment(post, parent=tombstone, agent=True)
    world.share(persona_id=PID)  # a link to the agent, not to the post
    world.capture()
    observed = world.observe()[post]
    assert (observed.comments, observed.shares) == (1, 0)


def test_images_have_watch_time_but_no_completion_rate(world: World) -> None:
    """The app reports completion 1 for every image."""
    image = world.post("image")
    world.view(image, 2500, 1.0)
    world.capture()
    observed = world.observe()[image]
    assert (observed.avg_watch_time_s, observed.completion_rate) == (2.5, None)


def test_posts_without_engagement_get_zeros_and_no_averages(world: World) -> None:
    post = world.post()
    assert world.capture() == 1
    assert counts(world.observe()[post]) == {
        "views": 0,
        "likes": 0,
        "dislikes": 0,
        "comments": 0,
        "saves": 0,
        "shares": 0,
        "avg_watch_time_s": None,
        "completion_rate": None,
        "like_ratio": None,
    }


def test_only_published_posts_are_captured(world: World) -> None:
    for status in ("pending_review", "rejected"):
        world.view(world.post(status=status))
    world.post(published_at=LATER)
    assert world.capture() == 0
    published = world.post(published_at=NOW)
    assert world.capture() == 1
    assert len(world.snapshots(published)) == 1


def test_a_snapshot_only_counts_what_had_happened_by_then(world: World) -> None:
    post = world.post()
    for at in (NOW, LATER):
        world.view(post, at=at)
        world.react(post, "like", at=at)
        world.react(post, "dislike", at=at)
        world.save(post, at=at)
        world.share(at=at, post_id=post)
        world.comment(post, at=at)
    expected = {"views", "likes", "dislikes", "comments", "saves", "shares"}
    for at, total in ((NOW, 1), (LATER, 2)):
        world.capture(at)
        observed = world.observe()[post]
        assert observed.model_dump(include=expected) == dict.fromkeys(expected, total)


# --- Idempotency and ordering ---


def test_capturing_the_same_moment_again_changes_nothing(world: World) -> None:
    post = world.post()
    world.view(post)
    assert world.capture() == 1
    world.view(post)  # recorded between two attempts
    new = world.post()
    assert world.capture() == 1  # only the post that had no snapshot yet
    assert world.snapshots(post) == [(NOW, 1)]
    assert world.snapshots(new) == [(NOW, 0)]


def test_capturing_the_same_moment_at_the_same_time(world: World) -> None:
    posts = [world.post() for _ in range(5)]

    async def scenario(client: PostgresPlatformClient) -> list[int]:
        return await asyncio.gather(*(client.capture_metrics(NOW) for _ in range(4)))

    assert sum(world.client(scenario)) == len(posts)
    assert all(len(world.snapshots(post)) == 1 for post in posts)


def test_every_capture_adds_a_snapshot_and_agents_read_the_newest(
    world: World,
) -> None:
    post = world.post()
    world.view(post)
    world.capture(NOW)
    assert world.observe()[post].views == 1

    world.view(post, completion=1)
    world.capture(LATER)
    assert world.snapshots(post) == [(NOW, 1), (LATER, 2)]
    observed = world.observe()[post]
    assert (observed.views, observed.completion_rate) == (2, 0.5)


def test_views_summed_into_days_still_count_in_the_next_snapshot(world: World) -> None:
    """The API's sweep deletes old anonymous views after adding them to `view_days`
    (ADR 0061): the lifetime numbers must not go down."""
    post = world.post()
    world.view(post, watch_time_ms=3000, completion=1.0)  # reached the end
    world.view(post, watch_time_ms=1000, completion=0.2)
    world.view(post, watch_time_ms=2000, completion=0.9)  # reached the end
    world.capture(NOW)
    before = world.observe()[post]
    assert (before.views, before.avg_watch_time_s, before.completion_rate) == (
        3,
        2.0,
        0.667,
    )

    # What the sweep does with the first two: sums them up, then deletes them.
    sql(world.db, "DELETE FROM platform.views WHERE watch_time_ms IN (3000, 1000)")
    world.insert(
        "view_days",
        day=(BEFORE - timedelta(days=100)).date(),
        post_id=post,
        views=2,
        watch_time_ms=4000,
        completed=1,
    )
    world.capture(LATER)
    after = world.observe()[post]
    assert (after.views, after.avg_watch_time_s, after.completion_rate) == (
        3,
        2.0,
        0.667,
    )


def test_a_late_capture_does_not_replace_a_newer_one(world: World) -> None:
    post = world.post()
    world.view(post)
    world.view(post, at=LATER)
    world.capture(LATER)
    world.capture(NOW)  # e.g. a retry that was stuck; written last
    assert world.snapshots(post) == [(LATER, 2), (NOW, 1)]
    assert world.observe()[post].views == 2


def test_undone_engagement_leaves_the_next_snapshot(world: World) -> None:
    post = world.post()
    world.react(post, "like")
    world.save(post)
    world.capture(NOW)
    for table in ("reactions", "saves"):
        sql(world.db, f"DELETE FROM platform.{table}")
    world.capture(LATER)
    observed = world.observe()[post]
    assert (observed.likes, observed.saves) == (0, 0)


# --- Seeded posts ---


def test_seeded_posts_keep_their_metrics_and_others_get_real_ones(
    world: World,
) -> None:
    run_db(world.db, lambda sessions: seed(sessions, now=NOW))
    run_db(world.db, lambda sessions: seed(sessions, now=NOW))  # still one snapshot
    real = world.post()
    persona = PERSONAS[0].core
    seeded = seed_id(f"post/{persona.handle}")
    world.view(seeded)
    world.view(real)

    assert world.capture() == 1
    # Far enough ahead to be newer than the seeded snapshot (captured when seeding).
    assert world.capture(datetime.now(UTC) + timedelta(days=1)) == 1
    assert len(world.snapshots(seeded)) == 1
    observed = world.observe(persona.id)[seeded]
    assert (observed.views, observed.likes, observed.saves) == (120, 14, 9)
    assert world.observe()[real].views == 1
    assert sql(
        world.db,
        "SELECT DISTINCT post_id FROM platform.post_metrics WHERE NOT seeded",
    ) == [(real,)]


# --- Retention ---

QUARTER = timedelta(minutes=15)


def every_15_minutes(start: datetime, end: datetime) -> list[datetime]:
    """From start (included) to end (excluded)."""
    return [start + n * QUARTER for n in range((end - start) // QUARTER)]


def test_keeps_everything_for_24_hours_then_hourly_then_daily(world: World) -> None:
    post = world.post()
    taken = every_15_minutes(NOW - timedelta(days=10), NOW + QUARTER)
    world.add_snapshots(post, *taken)

    deleted = world.prune()
    kept = world.kept(post)
    assert deleted == len(taken) - len(kept)

    day_ago, week_ago = NOW - timedelta(hours=24), NOW - timedelta(days=7)
    recent = [at for at in kept if at >= day_ago]
    hourly = [at for at in kept if week_ago <= at < day_ago]
    daily = [at for at in kept if at < week_ago]
    assert recent == [at for at in taken if at >= day_ago]
    # NOW is 12:00, so the limits fall on the hour but not on a day.
    last_quarter = timedelta(minutes=45)
    assert hourly == [
        week_ago + timedelta(hours=n) + last_quarter for n in range(6 * 24)
    ]
    midnight = (NOW - timedelta(days=10)).replace(hour=0)
    assert daily == [
        *(midnight + timedelta(days=n + 1) - QUARTER for n in range(3)),
        week_ago - QUARTER,  # so far, the newest of the day turning 7 days old
    ]
    assert world.prune() == 0  # idempotent


def test_limits_are_exact(world: World) -> None:
    """A snapshot exactly 24 hours (or 7 days) old isn't hourly (or daily) yet."""
    minute = timedelta(minutes=1)
    day_ago, week_ago = NOW - timedelta(hours=24), NOW - timedelta(days=7)
    same_hour = (day_ago, day_ago + minute)
    same_day = (week_ago - timedelta(hours=2), week_ago)
    for times in (same_hour, same_day):
        post = world.post()
        world.add_snapshots(post, *times)
        assert world.prune() == 0
        assert world.prune(NOW + 2 * minute) == 1
        assert world.kept(post) == [times[1]]


def test_a_day_turning_7_days_old_keeps_both_kinds(world: World) -> None:
    """Its first hour starts when it does, but they are still two separate periods."""
    at = datetime(2026, 11, 29, 0, 30, tzinfo=UTC)
    post = world.post()
    midnight = at - timedelta(days=7, minutes=30)
    daily, hourly = midnight + timedelta(minutes=15), midnight + timedelta(minutes=45)
    world.add_snapshots(post, midnight, daily, hourly)
    assert world.prune(at) == 1
    assert world.kept(post) == [daily, hourly]


def test_pruning_as_time_passes_gives_the_same_result(world: World) -> None:
    """As in production, after every capture, rather than once at the end."""
    often, once = world.post(), world.post()
    start = NOW - timedelta(days=9)
    taken = every_15_minutes(start, NOW + QUARTER)
    world.add_snapshots(often, *taken)
    for hours in range(0, 9 * 24 + 1, 5):
        world.prune(start + timedelta(hours=hours))
    world.add_snapshots(once, *taken)
    world.prune()
    assert world.kept(often) == world.kept(once)


def test_periods_are_utc_whatever_the_database_time_zone(world: World) -> None:
    [(name,)] = sql(world.db, "SELECT current_database()")
    sql(world.db, f"ALTER DATABASE \"{name}\" SET timezone TO 'Asia/Kolkata'")
    try:
        post = world.post()
        day = datetime(2026, 11, 10, tzinfo=UTC)
        # 18:30 UTC is midnight in India, and 18:15 and 18:45 the same UTC day.
        times = [day.replace(hour=18, minute=minute) for minute in (15, 45)]
        world.add_snapshots(post, *times)
        world.prune()
        assert world.kept(post) == times[1:]
    finally:
        sql(world.db, f'ALTER DATABASE "{name}" RESET timezone')


def test_each_post_is_thinned_out_separately(world: World) -> None:
    posts = [world.post() for _ in range(2)]
    old = NOW - timedelta(days=30)
    for post in posts:
        world.add_snapshots(post, old, old + QUARTER)
    assert world.prune() == 2
    assert all(world.kept(post) == [old + QUARTER] for post in posts)


def test_agents_still_read_the_newest_snapshot_after_pruning(world: World) -> None:
    """Even if captures stopped long ago."""
    post = world.post(published_at=NOW - timedelta(days=60))
    for days, hours in ((30, 2), (30, 1), (30, 0)):
        at = NOW - timedelta(days=days, hours=hours)
        world.view(post, at=at)
        world.capture(at)
    assert world.prune() == 2
    assert world.observe()[post].views == 3


def test_seeded_snapshots_are_never_deleted(world: World) -> None:
    post = world.post()
    old = NOW - timedelta(days=30)
    world.add_snapshots(post, old, old + QUARTER, seeded=True)
    assert world.prune() == 0
    assert len(world.kept(post)) == 2
