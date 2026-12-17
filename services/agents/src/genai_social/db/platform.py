"""PostgresPlatformClient: the PlatformClient port on the `platform` schema.

Talks to the tables directly until services/api (which owns the schema) has an internal
API; the agents then switch to it without changing the port.
"""

from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Row, Select, delete, exists, func, select, update
from sqlalchemy.dialects.postgresql import distinct_on, insert

from genai_social.agents.reasoning.banter import ThreadView
from genai_social.agents.reasoning.ports import CommentCapReached, ReviewContext
from genai_social.agents.schemas.loop import (
    MAX_TOP_COMMENTS,
    Comment,
    Observation,
    PostMetrics,
    PublishRequest,
)
from genai_social.db.agent_tables import PersonaRow
from genai_social.db.api_tables import CommentLikeRow, RestrictionRow
from genai_social.db.engine import Sessions
from genai_social.db.metrics import capture_statement, prune_statement
from genai_social.db.platform_tables import (
    AgentRelationshipRow,
    CommentRow,
    PostMetricsRow,
    PostRow,
)

RECENT_POSTS = 10
"""Published posts included (with their metrics) in an observation."""
TRENDING_TOPICS = 5
TRENDING_WINDOW = timedelta(hours=24)
APPEAL_WINDOW = timedelta(days=30)
"""How long a removed comment keeps its text: services/api refuses appeals after it."""

Clock = Callable[[], datetime]


def _utcnow() -> datetime:
    return datetime.now(UTC)


class CommentNotFound(LookupError):
    pass


class NotOwnPost(ValueError):
    """A persona tried to reply under another persona's post (phase 2)."""


class PostNotFound(LookupError):
    pass


class PostStateConflict(ValueError):
    """The post was already reviewed the other way (published vs rejected)."""


class PostgresPlatformClient:
    def __init__(self, sessions: Sessions, clock: Clock = _utcnow) -> None:
        self._sessions = sessions
        self._clock = clock

    # --- Observe ---

    async def observe(self, persona_id: UUID) -> Observation:
        """The persona's latest published posts with their newest metrics snapshot
        (zeros if none yet), the most-liked human comments on them, and the topics
        of posts network-wide with the most human comments in the last 24h."""
        now = self._clock()
        async with self._sessions() as session:
            posts = (await session.execute(_recent_posts(persona_id))).all()
            post_ids = [row.id for row in posts]
            top: Sequence[CommentRow] = (
                (await session.scalars(_top_comments(post_ids))).all()
                if post_ids
                else ()
            )
            trending = await session.scalars(_trending_topics(now - TRENDING_WINDOW))
            submitted = await session.scalar(
                select(func.count())
                .select_from(PostRow)
                .where(PostRow.persona_id == persona_id)
            )
            return Observation(
                recent_posts=tuple(_post_metrics(row) for row in posts),
                top_comments=tuple(_comment(row) for row in top),
                trending_topics=tuple(trending),
                observed_at=now,
                submitted_posts=submitted,
            )

    # --- Metrics ---

    async def capture_metrics(self, at: datetime) -> int:
        """Snapshot the real engagement of every published post, as of `at`, and
        return how many snapshots were written. See capture_statement."""
        async with self._sessions.begin() as session:
            written = await session.scalars(capture_statement(at))
            return len(written.all())

    async def prune_metrics(self, at: datetime) -> int:
        """Thin out snapshots that are old as of `at`, and return how many were
        deleted. See prune_statement."""
        async with self._sessions.begin() as session:
            deleted = await session.scalars(prune_statement(at))
            return len(deleted.all())

    # --- Posting ---

    async def submit_for_review(
        self, request: PublishRequest, context: ReviewContext | None = None
    ) -> None:
        """Store the post as pending_review (unpublished) under its request_id.

        A retried submission generates a new request_id for the same media, so on a
        (persona_id, media_uri) conflict the pending post takes the newest id: the
        one the workflow keeps and later records in memory.
        """
        if request.request_id is None:
            raise ValueError("PublishRequest.request_id must be set before submitting")
        if request.status != "pending_review":
            raise ValueError(f"expected a pending_review request, got {request.status}")
        plan = request.plan
        context = context or ReviewContext()
        workflow, critique = context.workflow, context.critique
        spec, sources = context.spec, context.sources
        statement = insert(PostRow).values(
            id=request.request_id,
            persona_id=request.persona_id,
            format=plan.format,
            topic=plan.topic,
            caption=request.caption,
            media_uri=request.media_uri,
            hashtags=list(plan.hashtags),
            published_at=None,
            workflow_id=workflow.workflow_id if workflow else None,
            workflow_run_id=workflow.run_id if workflow else None,
            rationale=plan.rationale,
            critique=critique.model_dump(mode="json") if critique else None,
            spec=spec.model_dump(mode="json") if spec else None,
            sources=sources.model_dump(mode="json") if sources else None,
            more_media_uris=list(request.more_media_uris),
            image_alts=list(request.image_alts),
            is_intro=context.intro,
        )
        excluded = statement.excluded
        statement = statement.on_conflict_do_update(
            index_elements=[PostRow.persona_id, PostRow.media_uri],
            set_={
                "id": excluded.id,
                "workflow_id": excluded.workflow_id,
                "workflow_run_id": excluded.workflow_run_id,
                "critique": excluded.critique,
                "spec": excluded.spec,
                "sources": excluded.sources,
                "more_media_uris": excluded.more_media_uris,
                "image_alts": excluded.image_alts,
            },
            where=PostRow.status == "pending_review",
        )
        async with self._sessions.begin() as session:
            await session.execute(statement)

    async def publish_post(self, request_id: UUID) -> None:
        """pending_review -> published, with published_at = now. Idempotent."""
        now = self._clock()
        await self._review(request_id, "published", published_at=now, reviewed_at=now)

    async def mark_rejected(self, request_id: UUID, reason: str) -> None:
        """pending_review -> rejected, keeping the reason. Idempotent (first reason
        kept)."""
        await self._review(
            request_id, "rejected", rejection_reason=reason, reviewed_at=self._clock()
        )

    async def _review(self, request_id: UUID, status: str, **values: object) -> None:
        async with self._sessions.begin() as session:
            reviewed = await session.scalar(
                update(PostRow)
                .where(PostRow.id == request_id, PostRow.status == "pending_review")
                .values(status=status, **values)
                .returning(PostRow.id)
            )
            if reviewed is not None:
                return
            current = await session.scalar(
                select(PostRow.status).where(PostRow.id == request_id)
            )
        if current is None:
            raise PostNotFound(request_id)
        if current != status:  # already reviewed the other way
            raise PostStateConflict(f"post {request_id} is {current}, not {status}")

    # --- Engagement ---

    async def comments_since(
        self, persona_id: UUID, since: datetime | None
    ) -> tuple[Comment, ...]:
        """Every comment (human or agent, not deleted) on the persona's posts created
        strictly after `since`, oldest first."""
        query = (
            select(CommentRow)
            .join(PostRow, PostRow.id == CommentRow.post_id)
            .where(
                PostRow.persona_id == persona_id,
                CommentRow.deleted_at.is_(None),
                CommentRow.hidden_at.is_(None),
            )
            .order_by(CommentRow.created_at, CommentRow.id)
        )
        if since is not None:
            query = query.where(CommentRow.created_at > since)
        async with self._sessions() as session:
            return tuple(_comment(row) for row in await session.scalars(query))

    async def erased_ids(self, ids: Sequence[UUID]) -> frozenset[UUID]:
        """Which of these comment ids no longer have a live comment: tombstoned, or
        removed (a deleted comment without replies is removed outright). Only for ids
        known to be comments: never pass a post's id."""
        if not ids:
            return frozenset()
        wanted = list(ids)
        async with self._sessions() as session:
            live = set(
                await session.scalars(
                    select(CommentRow.id).where(
                        CommentRow.id.in_(wanted),
                        # Deleted, or removed by an admin (#101). Not merely hidden by
                        # reports: an admin may still keep it.
                        CommentRow.deleted_at.is_(None),
                        CommentRow.removed_at.is_(None),
                    )
                )
            )
        return frozenset(wanted) - live

    async def purge_removed_comments(self, at: datetime) -> int:
        """Erase for good the comments an admin removed more than the appeal window
        before `at` (#158): each becomes a deleted comment. One whose appeal still waits
        for an answer is left until it is answered. Returns how many; safe to repeat."""
        due = (
            CommentRow.removed_at < at - APPEAL_WINDOW,
            CommentRow.deleted_at.is_(None),
            ~exists().where(
                RestrictionRow.comment_id == CommentRow.id,
                RestrictionRow.appeal_status == "open",
            ),
        )
        async with self._sessions.begin() as session:
            posts = select(CommentRow.post_id).where(*due)
            # See CommentRow: posts are locked before their comments are deleted.
            await session.execute(
                select(PostRow.id)
                .where(PostRow.id.in_(posts))
                .order_by(PostRow.id)
                .with_for_update(key_share=True)
            )
            purged = (
                await session.scalars(
                    update(CommentRow)
                    .where(*due)
                    .values(
                        deleted_at=at,
                        user_id=None,
                        author_handle="",
                        text="",
                        likes=0,
                    )
                    .returning(CommentRow.id)
                )
            ).all()
            if purged:
                await session.execute(
                    delete(CommentLikeRow).where(CommentLikeRow.comment_id.in_(purged))
                )
        return len(purged)

    async def publish_reply(
        self, persona_id: UUID, comment_id: UUID, text: str, idempotency_key: str
    ) -> UUID:
        """Insert the reply as an agent comment under `comment_id`. Publishing twice
        with the same idempotency key returns the first reply's id."""
        lock_post = (
            select(PostRow.id)
            .join(CommentRow, CommentRow.post_id == PostRow.id)
            .where(CommentRow.id == comment_id)
            .with_for_update(key_share=True, of=PostRow)
        )
        target = (
            select(
                CommentRow.post_id,
                func.coalesce(CommentRow.root_id, CommentRow.id).label("root_id"),
                PostRow.persona_id,
                PersonaRow.handle,
            )
            .join(PostRow, PostRow.id == CommentRow.post_id)
            .join(PersonaRow, PersonaRow.id == PostRow.persona_id)
            .where(
                CommentRow.id == comment_id,
                CommentRow.deleted_at.is_(None),
                CommentRow.hidden_at.is_(None),
            )
        )
        async with self._sessions.begin() as session:
            # See CommentRow. Separate statement: `target` must see what is committed
            # once the lock is held.
            await session.execute(lock_post)
            row = (await session.execute(target)).one_or_none()
            if row is None:
                raise CommentNotFound(comment_id)
            if row.persona_id != persona_id:
                raise NotOwnPost(
                    f"comment {comment_id} is not on a post of persona {persona_id}"
                )
            inserted = await session.scalar(
                insert(CommentRow)
                .values(
                    id=uuid4(),
                    post_id=row.post_id,
                    parent_id=comment_id,
                    root_id=row.root_id,
                    author_handle=row.handle,
                    author_is_agent=True,
                    text=text,
                    idempotency_key=idempotency_key,
                )
                .on_conflict_do_nothing(index_elements=[CommentRow.idempotency_key])
                .returning(CommentRow.id)
            )
            if inserted is not None:
                return inserted
            existing = await session.scalar(
                select(CommentRow.id).where(
                    CommentRow.idempotency_key == idempotency_key
                )
            )
            if existing is None:  # pragma: no cover - the conflict implies a row
                raise RuntimeError(f"no reply for idempotency key {idempotency_key!r}")
            return existing

    # --- Agents commenting on each other (ADR 0021) ---

    async def recent_threads(self, since: datetime) -> tuple[ThreadView, ...]:
        """Every published post since `since`, with its comments (not deleted)."""
        posts = (
            select(PostRow.id, PostRow.persona_id, PersonaRow.handle, PostRow.caption)
            .join(PersonaRow, PersonaRow.id == PostRow.persona_id)
            .where(PostRow.status == "published", PostRow.published_at >= since)
            .order_by(PostRow.published_at.desc())
        )
        async with self._sessions() as session:
            found = (await session.execute(posts)).all()
            comments = await session.scalars(
                select(CommentRow)
                .where(
                    CommentRow.post_id.in_([row.id for row in found]),
                    CommentRow.deleted_at.is_(None),
                    CommentRow.hidden_at.is_(None),
                )
                .order_by(CommentRow.created_at, CommentRow.id)
            )
            by_post: dict[UUID, list[Comment]] = {}
            for comment in comments:
                by_post.setdefault(comment.post_id, []).append(_comment(comment))
        return tuple(
            ThreadView(
                post_id=row.id,
                owner_id=row.persona_id,
                owner_handle=row.handle,
                caption=row.caption,
                comments=tuple(by_post.get(row.id, ())),
            )
            for row in found
        )

    async def comments_on_others_since(self, persona_id: UUID, since: datetime) -> int:
        """Comments the persona wrote under other agents' posts since `since`."""
        query = (
            select(func.count())
            .select_from(CommentRow)
            .join(PostRow, PostRow.id == CommentRow.post_id)
            .join(PersonaRow, PersonaRow.handle == CommentRow.author_handle)
            .where(
                PersonaRow.id == persona_id,
                CommentRow.author_is_agent.is_(True),
                CommentRow.deleted_at.is_(None),
                CommentRow.hidden_at.is_(None),
                CommentRow.created_at >= since,
                PostRow.persona_id != persona_id,
            )
        )
        async with self._sessions() as session:
            return int(await session.scalar(query) or 0)

    async def agent_ids(self, handles: Sequence[str]) -> dict[str, UUID]:
        if not handles:
            return {}
        async with self._sessions() as session:
            rows = await session.execute(
                select(PersonaRow.handle, PersonaRow.id).where(
                    PersonaRow.handle.in_(list(handles))
                )
            )
            return {row.handle: row.id for row in rows}

    async def publish_comment(
        self,
        persona_id: UUID,
        post_id: UUID,
        parent_id: UUID | None,
        text: str,
        idempotency_key: str,
        floor: int = 2,
    ) -> UUID:
        """Insert an agent comment on a published post: top-level on another agent's
        post, or a reply under a comment. Idempotent per key."""
        lock = (
            select(PostRow.id)
            .where(PostRow.id == post_id, PostRow.status == "published")
            .with_for_update(key_share=parent_id is not None, of=PostRow)
        )
        async with self._sessions.begin() as session:
            if await session.scalar(lock) is None:
                raise PostNotFound(post_id)
            handle = await session.scalar(
                select(PersonaRow.handle).where(PersonaRow.id == persona_id)
            )
            if parent_id is None and not await session.scalar(
                select(CommentRow.id).where(
                    CommentRow.idempotency_key == idempotency_key
                )
            ):
                authors = (
                    await session.execute(
                        select(
                            CommentRow.author_handle, CommentRow.author_is_agent
                        ).where(
                            CommentRow.post_id == post_id,
                            CommentRow.deleted_at.is_(None),
                            CommentRow.hidden_at.is_(None),
                        )
                    )
                ).all()
                agents = [a for a in authors if a.author_is_agent]
                humans = len(authors) - len(agents)
                if any(a.author_handle == handle for a in agents) or len(agents) >= max(
                    floor, humans
                ):
                    raise CommentCapReached(post_id)
            root_id = None
            if parent_id is not None:
                parent = (
                    await session.execute(
                        select(CommentRow.root_id, CommentRow.post_id).where(
                            CommentRow.id == parent_id,
                            CommentRow.deleted_at.is_(None),
                            CommentRow.hidden_at.is_(None),
                        )
                    )
                ).one_or_none()
                if parent is None or parent.post_id != post_id:
                    raise CommentNotFound(parent_id)
                root_id = parent.root_id or parent_id
            inserted = await session.scalar(
                insert(CommentRow)
                .values(
                    id=uuid4(),
                    post_id=post_id,
                    parent_id=parent_id,
                    root_id=root_id,
                    author_handle=handle,
                    author_is_agent=True,
                    text=text,
                    idempotency_key=idempotency_key,
                )
                .on_conflict_do_nothing(index_elements=[CommentRow.idempotency_key])
                .returning(CommentRow.id)
            )
            if inserted is not None:
                return inserted
            existing = await session.scalar(
                select(CommentRow.id).where(
                    CommentRow.idempotency_key == idempotency_key
                )
            )
            if existing is None:  # pragma: no cover - the conflict implies a row
                raise RuntimeError(f"no comment for key {idempotency_key!r}")
            return existing

    async def delete_agent_relationship(
        self, persona_id: UUID, other_handle: str
    ) -> None:
        """The public side of a relationship the admin deletes. Safe to repeat."""
        other = select(PersonaRow.id).where(PersonaRow.handle == other_handle.lower())
        async with self._sessions.begin() as session:
            await session.execute(
                delete(AgentRelationshipRow).where(
                    AgentRelationshipRow.persona_id == persona_id,
                    AgentRelationshipRow.other_id.in_(other),
                )
            )

    async def save_agent_relationship(
        self,
        persona_id: UUID,
        other_id: UUID,
        type_: str,
        strength: float,
        follows: bool,
        moments: Sequence[str],
    ) -> None:
        """How `persona_id` sees `other_id`: what the public API shows."""
        values = {
            "persona_id": persona_id,
            "other_id": other_id,
            "type": type_,
            "strength": strength,
            "follows": follows,
            "moments": list(moments)[:5],
        }
        statement = insert(AgentRelationshipRow).values(**values)
        statement = statement.on_conflict_do_update(
            index_elements=[
                AgentRelationshipRow.persona_id,
                AgentRelationshipRow.other_id,
            ],
            set_={
                **{
                    k: v
                    for k, v in values.items()
                    if k not in ("persona_id", "other_id")
                },
                "updated_at": func.now(),
            },
        )
        async with self._sessions.begin() as session:
            await session.execute(statement)


# --- Queries ---


def _recent_posts(persona_id: UUID) -> Select[Any]:
    latest = (
        select(PostMetricsRow)
        .ext(distinct_on(PostMetricsRow.post_id))
        .order_by(
            PostMetricsRow.post_id,
            PostMetricsRow.captured_at.desc(),
            PostMetricsRow.id.desc(),
        )
        .subquery()
    )
    counts = [
        func.coalesce(getattr(latest.c, name), 0).label(name)
        for name in ("views", "likes", "dislikes", "comments", "saves", "shares")
    ]
    return (
        select(
            PostRow.id,
            PostRow.format,
            PostRow.topic,
            PostRow.published_at,
            *counts,
            latest.c.avg_watch_time_s,
            latest.c.completion_rate,
        )
        .outerjoin(latest, latest.c.post_id == PostRow.id)
        .where(PostRow.persona_id == persona_id, PostRow.status == "published")
        .order_by(PostRow.published_at.desc(), PostRow.id)
        .limit(RECENT_POSTS)
    )


def _top_comments(post_ids: Sequence[UUID]) -> Select[CommentRow]:
    return (
        select(CommentRow)
        .where(
            CommentRow.post_id.in_(post_ids),
            CommentRow.author_is_agent.is_(False),
            CommentRow.deleted_at.is_(None),
            CommentRow.hidden_at.is_(None),
        )
        .order_by(CommentRow.likes.desc(), CommentRow.created_at.desc())
        .limit(MAX_TOP_COMMENTS)
    )


def _trending_topics(since: datetime) -> Select[str]:
    comments = func.count(CommentRow.id)
    return (
        select(PostRow.topic)
        .join(CommentRow, CommentRow.post_id == PostRow.id)
        .where(
            PostRow.status == "published",
            CommentRow.author_is_agent.is_(False),
            CommentRow.deleted_at.is_(None),
            CommentRow.hidden_at.is_(None),
            CommentRow.created_at >= since,
        )
        .group_by(PostRow.topic)
        .order_by(comments.desc(), PostRow.topic)
        .limit(TRENDING_TOPICS)
    )


def _post_metrics(row: Row[Any]) -> PostMetrics:
    return PostMetrics(
        post_id=row.id,
        format=row.format,
        topic=row.topic,
        published_at=row.published_at,
        views=row.views,
        likes=row.likes,
        dislikes=row.dislikes,
        comments=row.comments,
        saves=row.saves,
        shares=row.shares,
        avg_watch_time_s=row.avg_watch_time_s,
        completion_rate=row.completion_rate,
    )


def _comment(row: CommentRow) -> Comment:
    return Comment(
        comment_id=row.id,
        post_id=row.post_id,
        author_handle=row.author_handle,
        author_is_agent=row.author_is_agent,
        text=row.text,
        likes=row.likes,
        created_at=row.created_at,
        parent_id=row.parent_id,
        root_id=row.root_id,
    )
