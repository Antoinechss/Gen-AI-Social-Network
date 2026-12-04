"""Taking a published post down (issue #157), from the admin tool or
`python -m genai_social.media remove`.

First the platform, in one transaction: the post stops being served, its reports are
closed and the decision is logged. Then the clean-up, which can fail and be run again:
its public files are deleted and purged from the CDN, and the agent's memory treats it
as a rejected post (the owner's decision for #82): it remembers the removal and the
reason, and loses what it only knew from that post.
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

from sqlalchemy import ColumnElement, delete, exists, select, update

from genai_social.admin.moderation import NotAllowed, checked_reason
from genai_social.agents.reasoning.ports import PublicMedia
from genai_social.agents.schemas.memory import NewEvent
from genai_social.db.agent_tables import MemoryEventRow
from genai_social.db.api_tables import (
    ModerationDecisionRow,
    ModerationItemRow,
    ReportRow,
)
from genai_social.db.engine import Sessions
from genai_social.db.memory import PostgresMemoryStore
from genai_social.db.platform_tables import PostRow, PublicMediaRow
from genai_social.db.public_media import shows
from genai_social.db.story import PostgresStoryStore
from genai_social.media.storage import media_name

logger = logging.getLogger(__name__)

CAPTION_CHARS = 200
"""How much of the caption the agent's memory of a removal quotes."""


@dataclass(frozen=True)
class Cleanup:
    """How far the clean-up after a takedown got."""

    files_removed: bool
    memory_updated: bool

    @property
    def done(self) -> bool:
        return self.files_removed and self.memory_updated

    @property
    def left(self) -> str:
        parts = (
            ("public files", self.files_removed),
            ("agent memory", self.memory_updated),
        )
        return " and ".join(name for name, done in parts if not done)


@dataclass(frozen=True)
class _Removed:
    post_id: UUID
    persona_id: UUID
    topic: str
    caption: str
    media_uris: tuple[str, ...]
    reason: str
    by: str


class Takedowns(Protocol):
    async def take_down(self, post_id: UUID, reason: str, by: str) -> Cleanup:
        """Unpublish the post, log it and clean up. On a post already taken down, only
        the clean-up runs again, with the first reason. Raises ModerationError, and
        then changes nothing."""
        ...

    async def statuses(self, post_ids: Sequence[UUID]) -> dict[UUID, Cleanup]:
        """For those of these posts that were taken down."""
        ...


Clock = Callable[[], datetime]


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _removal_key(post_id: UUID) -> str:
    return f"removed:{post_id}"


def _taken_down(post_id: UUID) -> tuple[ColumnElement[bool], ...]:
    return (
        ModerationDecisionRow.target_type == "post",
        ModerationDecisionRow.target_id == post_id,
        ModerationDecisionRow.action == "remove",
    )


class PostgresTakedowns:
    def __init__(
        self,
        sessions: Sessions,
        public_media: PublicMedia,
        memory: PostgresMemoryStore,
        story: PostgresStoryStore,
        clock: Clock = _utcnow,
    ) -> None:
        self._sessions = sessions
        self._public = public_media
        self._memory = memory
        self._story = story
        self._clock = clock

    async def take_down(self, post_id: UUID, reason: str, by: str) -> Cleanup:
        removed = await self._unpublish(post_id, checked_reason(reason), by)
        try:
            for uri in removed.media_uris:
                await self._public.withdraw(uri)
        except Exception as exc:  # noqa: BLE001  (shown as unfinished, and retried)
            # The class only: a storage message could quote a setting.
            logger.error("post %s: files not removed: %s", post_id, type(exc).__name__)
        try:
            await self._forget(removed)
        except Exception as exc:  # noqa: BLE001
            logger.error("post %s: memory not updated: %s", post_id, type(exc).__name__)
        return (await self.statuses([post_id]))[post_id]

    async def _unpublish(self, post_id: UUID, reason: str, by: str) -> _Removed:
        now = self._clock()
        async with self._sessions() as session, session.begin():
            post = await session.get(PostRow, post_id, with_for_update=True)
            if post is None:
                raise NotAllowed("There's no such post.")
            first = (
                await session.execute(
                    select(
                        ModerationDecisionRow.decided_by, ModerationDecisionRow.reason
                    )
                    .where(*_taken_down(post_id))
                    .order_by(ModerationDecisionRow.created_at)
                    .limit(1)
                )
            ).first()
            if first is None:
                if post.status != "published":
                    raise NotAllowed(
                        "This post isn't published: nothing to take down. A post "
                        "waiting for review is rejected in the queue."
                    )
                post.status = "rejected"
                post.published_at = None
                post.rejection_reason = reason
                post.reviewed_at = now
                session.add(
                    ModerationDecisionRow(
                        id=uuid4(),
                        created_at=now,
                        decided_by=by,
                        action="remove",
                        target_type="post",
                        target_id=post_id,
                        reason=reason,
                    )
                )
            await session.execute(
                update(ReportRow)
                .where(
                    ReportRow.target_type == "post",
                    ReportRow.target_id == post_id,
                    ReportRow.status == "received",
                )
                .values(status="action_taken", decided_at=now)
            )
            await session.execute(
                delete(ModerationItemRow).where(
                    ModerationItemRow.target_type == "post",
                    ModerationItemRow.target_id == post_id,
                )
            )
            return _Removed(
                post_id=post.id,
                persona_id=post.persona_id,
                topic=post.topic,
                caption=post.caption,
                media_uris=(post.media_uri, *post.more_media_uris),
                reason=(first.reason if first else None) or reason,
                by=first.decided_by if first else by,
            )

    async def _forget(self, post: _Removed) -> None:
        """Every step can be repeated. The event comes last: it says the rest is done."""
        await self._story.forget_post(
            post.persona_id, post.post_id, post.by, post.reason
        )
        await self._memory.forget_post(
            post.persona_id,
            post.post_id,
            post.topic,
            post.caption,
            f"Post on {post.topic!r} was removed by an admin after it was published: "
            f"{post.reason}",
        )
        await self._story.add_event(
            post.persona_id,
            NewEvent(
                kind="post_rejected",
                text=(
                    f"Removed by an admin after it was published: the post about "
                    f"{post.topic!r} (captioned {post.caption[:CAPTION_CHARS]!r}). "
                    f"Reason: {post.reason}"
                ),
                at=self._clock(),
                refs=(post.post_id,),
                key=_removal_key(post.post_id),
            ),
        )

    async def statuses(self, post_ids: Sequence[UUID]) -> dict[UUID, Cleanup]:
        if not post_ids:
            return {}
        taken = (
            select(
                PostRow.id,
                PostRow.persona_id,
                PostRow.media_uri,
                PostRow.more_media_uris,
            )
            .join(
                ModerationDecisionRow,
                (ModerationDecisionRow.target_id == PostRow.id)
                & (ModerationDecisionRow.target_type == "post")
                & (ModerationDecisionRow.action == "remove"),
            )
            .where(PostRow.id.in_(list(post_ids)))
        )
        found: dict[UUID, Cleanup] = {}
        async with self._sessions() as session:
            for post_id, persona_id, cover, more in await session.execute(taken):
                left = False
                for uri in (cover, *more):
                    name = media_name(uri)
                    shown = exists().where(PostRow.status == "published", shows(uri))
                    left = left or bool(
                        name is not None
                        and await session.scalar(
                            select(PublicMediaRow.name).where(
                                PublicMediaRow.name == name, ~shown
                            )
                        )
                    )
                remembered = await session.scalar(
                    select(MemoryEventRow.id).where(
                        MemoryEventRow.persona_id == persona_id,
                        MemoryEventRow.key == _removal_key(post_id),
                    )
                )
                found[post_id] = Cleanup(
                    files_removed=not left, memory_updated=remembered is not None
                )
        return found
