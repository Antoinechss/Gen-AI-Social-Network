"""PostgresMemoryStore: the MemoryStore port on the `agent` schema, with pgvector."""

import logging
from collections.abc import Sequence
from datetime import datetime
from uuid import UUID, uuid5

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from genai_social.agents.reasoning.ports import (
    EMBEDDING_DIMENSIONS,
    RECENT_TOPICS_WINDOW,
    BudgetExceeded,
    Embedder,
    TopicMatch,
    Vector,
)
from genai_social.agents.schemas.engagement import DailyReflection, ReplyRecord
from genai_social.agents.schemas.loop import PublishRequest
from genai_social.db.agent_tables import (
    DailyReflectionRow,
    EngagementCursorRow,
    LifeEventRow,
    PostMemoryRow,
    ReplyRow,
    ReviewFeedbackRow,
)
from genai_social.db.engine import Sessions

logger = logging.getLogger(__name__)


class PostgresMemoryStore:
    def __init__(self, sessions: Sessions, embedder: Embedder) -> None:
        self._sessions = sessions
        self._embedder = embedder

    async def _embed(self, persona_id: UUID, text: str) -> Vector:
        [vector] = await self._embedder.embed([text], persona_id=persona_id)
        if len(vector) != EMBEDDING_DIMENSIONS:
            raise ValueError(
                f"embedder returned {len(vector)} dimensions, expected {EMBEDDING_DIMENSIONS}"
            )
        return vector

    async def _embed_if_affordable(self, persona_id: UUID, text: str) -> Vector | None:
        """For memories that must be stored whatever the budget (they record what an
        admin already approved): without one, they are kept without an embedding."""
        try:
            return await self._embed(persona_id, text)
        except BudgetExceeded as exc:
            logger.warning("memory of %s stored unembedded: %s", persona_id, exc)
            return None

    # --- Posts and topics ---

    async def record_post(self, request: PublishRequest) -> None:
        """Store a reviewed post under its request_id (idempotent).

        Requests recorded before request_id existed fall back to an id derived
        from (persona, media_uri).
        """
        if request.status == "pending_review":
            raise ValueError("only approved or rejected posts are stored in memory")
        plan = request.plan
        statement = insert(PostMemoryRow).values(
            post_id=request.request_id or uuid5(request.persona_id, request.media_uri),
            persona_id=request.persona_id,
            topic=plan.topic,
            topic_embedding=await self._embed_if_affordable(
                request.persona_id, plan.topic
            ),
            status=request.status,
            summary=f"{plan.angle}: {plan.hook}",
        )
        async with self._sessions.begin() as session:
            await session.execute(statement.on_conflict_do_nothing())

    async def recent_topics(self, persona_id: UUID, limit: int) -> tuple[str, ...]:
        """Topics of the last `limit` approved posts, oldest first."""
        query = (
            select(PostMemoryRow.topic)
            .where(
                PostMemoryRow.persona_id == persona_id,
                PostMemoryRow.status == "approved",
            )
            .order_by(PostMemoryRow.created_at.desc())
            .limit(limit)
        )
        async with self._sessions() as session:
            topics = (await session.scalars(query)).all()
        return tuple(reversed(topics))

    async def similar_topics(
        self,
        persona_id: UUID,
        topic: str,
        threshold: float,
        *,
        recent: int = RECENT_TOPICS_WINDOW,
    ) -> tuple[TopicMatch, ...]:
        recent_posts = (
            select(PostMemoryRow.topic, PostMemoryRow.topic_embedding)
            .where(
                PostMemoryRow.persona_id == persona_id,
                PostMemoryRow.status == "approved",
            )
            .order_by(PostMemoryRow.created_at.desc())
            .limit(recent)
            .subquery()
        )
        distance = recent_posts.c.topic_embedding.cosine_distance(
            await self._embed(persona_id, topic)
        )
        similarity = (1 - distance).label("similarity")
        query = (
            select(recent_posts.c.topic, similarity)
            .where(similarity >= threshold)
            .order_by(distance)
        )
        async with self._sessions() as session:
            rows = (await session.execute(query)).all()
        return tuple(TopicMatch(row.topic, float(row.similarity)) for row in rows)

    async def forget_post(
        self,
        persona_id: UUID,
        post_id: UUID,
        topic: str,
        summary: str,
        feedback: str,
    ) -> None:
        """A post the admin took down: remembered as rejected, so its topic no longer
        counts as covered, its life event goes, and planning is told why (once). Safe to
        repeat, and a late record_post changes nothing."""
        rejected = insert(PostMemoryRow).values(
            post_id=post_id,
            persona_id=persona_id,
            topic=topic,
            topic_embedding=None,
            status="rejected",
            summary=summary,
        )
        async with self._sessions.begin() as session:
            await session.execute(
                rejected.on_conflict_do_update(
                    index_elements=[PostMemoryRow.post_id],
                    set_={"status": "rejected"},
                )
            )
            await session.execute(
                delete(LifeEventRow).where(
                    LifeEventRow.persona_id == persona_id,
                    LifeEventRow.request_id == post_id,
                )
            )
            if not await session.scalar(
                select(ReviewFeedbackRow.id)
                .where(
                    ReviewFeedbackRow.persona_id == persona_id,
                    ReviewFeedbackRow.feedback == feedback,
                )
                .limit(1)
            ):
                session.add(ReviewFeedbackRow(persona_id=persona_id, feedback=feedback))

    # --- Life events ---

    async def life_events(
        self, persona_id: UUID, since: datetime | None = None
    ) -> tuple[str, ...]:
        query = (
            select(LifeEventRow.event)
            .where(LifeEventRow.persona_id == persona_id)
            .order_by(LifeEventRow.created_at, LifeEventRow.id)
        )
        if since is not None:
            query = query.where(LifeEventRow.created_at > since)
        async with self._sessions() as session:
            return tuple((await session.scalars(query)).all())

    async def log_life_event(
        self, persona_id: UUID, event: str, request_id: UUID | None = None
    ) -> None:
        """Idempotent per request_id (unique; nulls never conflict)."""
        statement = insert(LifeEventRow).values(
            persona_id=persona_id,
            event=event,
            embedding=await self._embed_if_affordable(persona_id, event),
            request_id=request_id,
        )
        async with self._sessions.begin() as session:
            await session.execute(
                statement.on_conflict_do_nothing(
                    index_elements=[LifeEventRow.request_id]
                )
            )

    # --- Review feedback ---

    async def record_review_feedback(self, persona_id: UUID, feedback: str) -> None:
        async with self._sessions.begin() as session:
            session.add(ReviewFeedbackRow(persona_id=persona_id, feedback=feedback))

    async def review_feedback(self, persona_id: UUID, limit: int) -> tuple[str, ...]:
        query = (
            select(ReviewFeedbackRow.feedback)
            .where(ReviewFeedbackRow.persona_id == persona_id)
            .order_by(ReviewFeedbackRow.created_at.desc(), ReviewFeedbackRow.id.desc())
            .limit(limit)
        )
        async with self._sessions() as session:
            return tuple(reversed((await session.scalars(query)).all()))

    async def review_feedback_since(
        self, persona_id: UUID, since: datetime
    ) -> tuple[str, ...]:
        query = (
            select(ReviewFeedbackRow.feedback)
            .where(
                ReviewFeedbackRow.persona_id == persona_id,
                ReviewFeedbackRow.created_at >= since,
            )
            .order_by(ReviewFeedbackRow.created_at, ReviewFeedbackRow.id)
        )
        async with self._sessions() as session:
            return tuple((await session.scalars(query)).all())

    # --- Engagement ---

    async def engagement_cursor(self, persona_id: UUID) -> datetime | None:
        async with self._sessions() as session:
            row = await session.get(EngagementCursorRow, persona_id)
        return row.cursor if row else None

    async def set_engagement_cursor(self, persona_id: UUID, cursor: datetime) -> None:
        statement = insert(EngagementCursorRow).values(
            persona_id=persona_id, cursor=cursor
        )
        statement = statement.on_conflict_do_update(
            index_elements=[EngagementCursorRow.persona_id],
            set_={"cursor": cursor, "updated_at": func.now()},
        )
        async with self._sessions.begin() as session:
            await session.execute(statement)

    async def replied_comment_ids(
        self, persona_id: UUID, comment_ids: Sequence[UUID]
    ) -> frozenset[UUID]:
        if not comment_ids:
            return frozenset()
        query = select(ReplyRow.comment_id).where(
            ReplyRow.persona_id == persona_id, ReplyRow.comment_id.in_(comment_ids)
        )
        async with self._sessions() as session:
            return frozenset((await session.scalars(query)).all())

    async def record_reply(self, persona_id: UUID, reply: ReplyRecord) -> None:
        """Idempotent: a second reply record for the same comment is ignored."""
        statement = insert(ReplyRow).values(
            reply_id=reply.reply_id,
            persona_id=persona_id,
            comment_id=reply.comment_id,
            post_id=reply.post_id,
            text=reply.text,
            created_at=reply.replied_at,
        )
        async with self._sessions.begin() as session:
            await session.execute(statement.on_conflict_do_nothing())

    async def replies_since(
        self, persona_id: UUID, since: datetime
    ) -> tuple[ReplyRecord, ...]:
        query = (
            select(ReplyRow)
            .where(ReplyRow.persona_id == persona_id, ReplyRow.created_at >= since)
            .order_by(ReplyRow.created_at)
        )
        async with self._sessions() as session:
            rows = (await session.scalars(query)).all()
        return tuple(
            ReplyRecord(
                reply_id=row.reply_id,
                comment_id=row.comment_id,
                post_id=row.post_id,
                text=row.text,
                replied_at=row.created_at,
            )
            for row in rows
        )

    # --- Daily reflections ---

    async def store_daily_reflection(
        self, persona_id: UUID, reflection: DailyReflection, at: datetime
    ) -> None:
        row = DailyReflectionRow(
            persona_id=persona_id,
            data=reflection.model_dump(mode="json"),
            created_at=at,
        )
        async with self._sessions.begin() as session:
            session.add(row)

    async def reflection_comment_ids(self, persona_id: UUID) -> tuple[UUID, ...]:
        async with self._sessions() as session:
            rows = await session.scalars(
                select(DailyReflectionRow.data).where(
                    DailyReflectionRow.persona_id == persona_id
                )
            )
            return tuple(
                dict.fromkeys(
                    UUID(i) for data in rows for i in data.get("comment_ids", ())
                )
            )

    async def erase_reflections(
        self, persona_id: UUID, comment_ids: Sequence[UUID]
    ) -> int:
        gone = {str(i) for i in comment_ids}
        async with self._sessions.begin() as session:
            rows = (
                await session.execute(
                    select(DailyReflectionRow.id, DailyReflectionRow.data).where(
                        DailyReflectionRow.persona_id == persona_id
                    )
                )
            ).all()
            ids = [
                row_id
                for row_id, data in rows
                if gone & set(data.get("comment_ids", ()))
            ]
            if ids:
                await session.execute(
                    delete(DailyReflectionRow).where(DailyReflectionRow.id.in_(ids))
                )
            return len(ids)

    async def latest_daily_reflection(self, persona_id: UUID) -> DailyReflection | None:
        query = (
            select(DailyReflectionRow.data)
            .where(DailyReflectionRow.persona_id == persona_id)
            .order_by(
                DailyReflectionRow.created_at.desc(), DailyReflectionRow.id.desc()
            )
            .limit(1)
        )
        async with self._sessions() as session:
            data = await session.scalar(query)
        return DailyReflection.model_validate(data) if data is not None else None
