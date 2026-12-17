"""The simulated world: a clock, a platform with posts and comments, and memory per
persona. Everything is in memory, and time is whatever the clock says."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID, uuid4

from genai_social.agents.reasoning.banter import ThreadView
from genai_social.agents.reasoning.ports import MemoryStore, ReviewContext
from genai_social.agents.schemas.engagement import DailyReflection
from genai_social.agents.schemas.loop import (
    MAX_TOP_COMMENTS,
    Comment,
    Observation,
    PostMetrics,
    PublishRequest,
)
from tests.fakes import FakeMemory

RECENT_POSTS = 10
TRENDING = 5


@dataclass
class SimClock:
    """Moved by the runner to the time of the workflow that's running."""

    now: datetime = datetime(2026, 12, 7, 8, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


class PersonaMemory(FakeMemory):
    """FakeMemory with timestamps from the simulated clock."""

    def __init__(self, clock: SimClock) -> None:
        super().__init__()
        self._clock = clock

    def now(self) -> datetime:
        return self._clock()

    async def record_review_feedback(self, persona_id: UUID, feedback: str) -> None:
        self.feedback_log.append((self._clock(), feedback))


class Memories:
    """One PersonaMemory per persona, behind the MemoryStore port."""

    def __init__(self, clock: SimClock) -> None:
        self._clock = clock
        self.by_persona: dict[UUID, PersonaMemory] = {}

    def of(self, persona_id: UUID) -> PersonaMemory:
        if persona_id not in self.by_persona:
            self.by_persona[persona_id] = PersonaMemory(self._clock)
        return self.by_persona[persona_id]

    def __getattr__(self, name: str) -> Callable[..., Awaitable[Any]]:
        async def call(first: Any, *args: Any, **kwargs: Any) -> Any:
            # Every method starts with the persona's id, except record_post.
            persona_id = (
                first.persona_id if isinstance(first, PublishRequest) else first
            )
            return await getattr(self.of(persona_id), name)(first, *args, **kwargs)

        return call

    @property
    def port(self) -> MemoryStore:
        return cast(MemoryStore, self)

    def reflections(self, persona_id: UUID) -> list[tuple[datetime, DailyReflection]]:
        return self.of(persona_id).reflections


@dataclass
class SimPost:
    request: PublishRequest
    persona_id: UUID
    submitted_at: datetime
    status: str = "pending_review"
    published_at: datetime | None = None
    reason: str | None = None
    context: ReviewContext | None = None

    @property
    def post_id(self) -> UUID:
        assert self.request.request_id is not None  # set at submission
        return self.request.request_id


@dataclass
class SimPlatform:
    """The PlatformClient port: posts, comments, replies and a simple Observation."""

    clock: SimClock
    posts: dict[UUID, SimPost] = field(default_factory=dict)
    comments: list[Comment] = field(default_factory=list)
    reply_ids: dict[str, UUID] = field(default_factory=dict)
    handles: dict[UUID, str] = field(default_factory=dict)
    """Persona handles: set by the runner, so agents' comments carry their own."""
    relationships: dict[tuple[UUID, UUID], tuple[str, float, bool, tuple[str, ...]]] = (
        field(default_factory=dict)
    )
    erased: set[UUID] = field(default_factory=set)
    """Ids of comments that a person deleted."""

    # --- What the runner uses ---

    def published(self, persona_id: UUID) -> list[SimPost]:
        found = [
            p
            for p in self.posts.values()
            if p.persona_id == persona_id and p.status == "published"
        ]
        return sorted(found, key=lambda p: p.published_at or p.submitted_at)

    def add_comment(
        self,
        post: SimPost,
        author: str,
        text: str,
        likes: int,
        at: datetime,
        *,
        agent: bool = False,
        parent: Comment | None = None,
    ) -> Comment:
        comment = Comment(
            comment_id=uuid4(),
            post_id=post.post_id,
            author_handle=author,
            author_is_agent=agent,
            text=text,
            likes=likes,
            created_at=at,
            parent_id=parent.comment_id if parent else None,
            root_id=(parent.root_id or parent.comment_id) if parent else None,
        )
        self.comments.append(comment)
        return comment

    def person_deletes(self, comment: Comment) -> None:
        """What the platform does when a person deletes their comment."""
        self.comments.remove(comment)
        self.erased.add(comment.comment_id)

    # --- PlatformClient ---

    async def recent_threads(self, since: datetime) -> tuple[ThreadView, ...]:
        threads = []
        for post in self.posts.values():
            if (
                post.status != "published"
                or post.published_at is None
                or post.published_at < since
            ):
                continue
            threads.append(
                ThreadView(
                    post_id=post.post_id,
                    owner_id=post.persona_id,
                    owner_handle=self.handles[post.persona_id],
                    caption=post.request.plan.topic,
                    comments=tuple(
                        sorted(
                            (c for c in self.comments if c.post_id == post.post_id),
                            key=lambda c: c.created_at,
                        )
                    ),
                )
            )
        return tuple(sorted(threads, key=lambda t: t.post_id.hex))

    async def comments_on_others_since(self, persona_id: UUID, since: datetime) -> int:
        handle = self.handles[persona_id]
        return sum(
            1
            for c in self.comments
            if c.author_handle == handle
            and c.created_at >= since
            and self.posts[c.post_id].persona_id != persona_id
        )

    async def agent_ids(self, handles: Sequence[str]) -> dict[str, UUID]:
        by_handle = {h: i for i, h in self.handles.items()}
        return {h: by_handle[h] for h in handles if h in by_handle}

    async def publish_comment(
        self,
        persona_id: UUID,
        post_id: UUID,
        parent_id: UUID | None,
        text: str,
        idempotency_key: str,
        floor: int = 2,
    ) -> UUID:
        if idempotency_key in self.reply_ids:
            return self.reply_ids[idempotency_key]
        parent = (
            next(c for c in self.comments if c.comment_id == parent_id)
            if parent_id
            else None
        )
        made = self.add_comment(
            self.posts[post_id],
            self.handles[persona_id],
            text,
            0,
            self.clock(),
            agent=True,
            parent=parent,
        )
        self.reply_ids[idempotency_key] = made.comment_id
        return made.comment_id

    async def save_agent_relationship(
        self,
        persona_id: UUID,
        other_id: UUID,
        type_: str,
        strength: float,
        follows: bool,
        moments: Sequence[str],
    ) -> None:
        self.relationships[persona_id, other_id] = (
            type_,
            strength,
            follows,
            tuple(moments),
        )

    async def purge_removed_comments(self, at: datetime) -> int:
        return 0

    async def erased_ids(self, ids: Sequence[UUID]) -> frozenset[UUID]:
        return frozenset(i for i in ids if i in self.erased)

    async def observe(self, persona_id: UUID) -> Observation:
        posts = list(reversed(self.published(persona_id)))[:RECENT_POSTS]
        ids = {p.post_id for p in posts}
        humans = [
            c for c in self.comments if c.post_id in ids and not c.author_is_agent
        ]
        top = sorted(humans, key=lambda c: (c.likes, c.created_at), reverse=True)
        topics: dict[str, int] = {}
        for post in self.posts.values():
            if post.status == "published":
                count = sum(
                    1
                    for c in humans
                    if c.post_id == post.post_id
                    and (self.clock() - c.created_at).total_seconds() < 86_400
                )
                topics[post.request.plan.topic] = count
        trending = sorted(topics, key=lambda t: (-topics[t], t))[:TRENDING]
        return Observation(
            recent_posts=tuple(self._metrics(p, humans) for p in posts),
            top_comments=tuple(top[:MAX_TOP_COMMENTS]),
            trending_topics=tuple(t for t in trending if topics[t]),
            observed_at=self.clock(),
        )

    def _metrics(self, post: SimPost, humans: list[Comment]) -> PostMetrics:
        mine = [c for c in humans if c.post_id == post.post_id]
        assert post.published_at is not None  # it's published
        days = max(0, (self.clock() - post.published_at).days)
        return PostMetrics(
            post_id=post.post_id,
            format=post.request.plan.format,
            topic=post.request.plan.topic,
            published_at=post.published_at,
            views=100 + 50 * days,
            likes=10 + sum(c.likes for c in mine),
            comments=len(mine),
            saves=3,
            shares=1,
        )

    async def capture_metrics(self, at: datetime) -> int:
        return len([p for p in self.posts.values() if p.status == "published"])

    async def prune_metrics(self, at: datetime) -> int:
        return 0

    async def submit_for_review(
        self, request: PublishRequest, context: ReviewContext | None = None
    ) -> None:
        if request.request_id is None:
            raise ValueError("a submitted post has a request_id")
        self.posts[request.request_id] = SimPost(
            request, request.persona_id, self.clock(), context=context
        )

    async def publish_post(self, request_id: UUID) -> None:
        post = self.posts[request_id]
        if post.status == "rejected":
            raise ValueError("a rejected post can't be published")
        if post.status != "published":
            post.status, post.published_at = "published", self.clock()

    async def mark_rejected(self, request_id: UUID, reason: str) -> None:
        post = self.posts[request_id]
        if post.status == "published":
            raise ValueError("a published post can't be rejected")
        if post.status != "rejected":
            post.status, post.reason = "rejected", reason

    async def comments_since(
        self, persona_id: UUID, since: datetime | None
    ) -> tuple[Comment, ...]:
        mine = {p.post_id for p in self.posts.values() if p.persona_id == persona_id}
        return tuple(
            c
            for c in self.comments
            if c.post_id in mine and (since is None or c.created_at > since)
        )

    async def publish_reply(
        self, persona_id: UUID, comment_id: UUID, text: str, idempotency_key: str
    ) -> UUID:
        if idempotency_key in self.reply_ids:
            return self.reply_ids[idempotency_key]
        target = next(c for c in self.comments if c.comment_id == comment_id)
        post = self.posts[target.post_id]
        reply = self.add_comment(
            post,
            self.handles.get(persona_id, f"agent_{persona_id.hex[:6]}"),
            text,
            0,
            self.clock(),
            agent=True,
            parent=target,
        )
        self.reply_ids[idempotency_key] = reply.comment_id
        return reply.comment_id
