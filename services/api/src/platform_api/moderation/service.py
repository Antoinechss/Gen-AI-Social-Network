"""The pipeline: score, decide, and keep what an admin should see.

Comments and usernames are judged before they show. A block is refused with a short
reason (a 422 on the text). A queue decision publishes at once and records an item. If the
classifier is down, the text publishes (fail open), an item is recorded as 'pending', and
`rescore_pending` scores it later. Only scores are kept, never the text.
"""

import hashlib
import hmac
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from platform_api.moderation.classifier import Classifier, ClassifierDown
from platform_api.moderation.rules import rule_scores
from platform_api.moderation.thresholds import Decision, Thresholds, decide
from platform_api.problems import Problem, validation_failed
from platform_api.tables import (
    CommentRow,
    ModerationBlockRow,
    ModerationItemRow,
    UserRow,
)

Target = Literal["comment", "username"]

BLOCK_RETENTION = timedelta(days=30)
"""How long a blocked comment's hash is kept (for the admin's author history, #101).
Posting it again is only refused within the retry window."""


@dataclass(frozen=True)
class Judgement:
    decision: Decision
    scores: Mapping[str, float]
    scored: bool
    """False if the classifier was down: only the code rules were applied."""


@dataclass(frozen=True)
class Moderator:
    """Shared by every request. `classifier` is None when moderation is off."""

    classifier: Classifier | None
    thresholds: Thresholds
    hash_key: bytes = b""
    """Secret for the hash of blocked texts: without it a short blocked text (a phone
    number) could be recovered from its hash."""

    @property
    def enabled(self) -> bool:
        return self.classifier is not None

    async def judge(self, text: str) -> Judgement:
        scores = dict(
            rule_scores(text)
        )  # code first: it works with the classifier down
        scored = True
        if self.classifier is not None:
            try:
                scores |= {
                    name: max(score, scores.get(name, 0.0))
                    for name, score in (await self.classifier.score(text)).items()
                }
            except ClassifierDown:
                scored = False
        return Judgement(decide(scores, self.thresholds), scores, scored)


def text_hash(text: str, key: bytes = b"") -> str:
    """The same for a comment posted again with other spacing or capitals. Keyed."""
    normal = re.sub(r"\s+", " ", text.casefold()).strip()
    return hmac.new(key, normal.encode(), hashlib.sha256).hexdigest()


def blocked(reason: str, pointer: str) -> Problem:
    return validation_failed((pointer, reason))


@dataclass(frozen=True)
class Prejudged:
    """What `prejudge` found before the request took any lock."""

    judgement: Judgement | None = None
    """None: not scored (moderation is off, the post doesn't exist, or the caller isn't
    a user): scored later if it publishes."""
    refused: str | None = None
    """The reason of an identical comment blocked within the retry window."""


async def recent_block(
    session: AsyncSession, moderator: Moderator, user_id: UUID, text: str
) -> str | None:
    since = datetime.now(UTC) - moderator.thresholds.retry_window
    return await session.scalar(
        select(ModerationBlockRow.reason)
        .where(
            ModerationBlockRow.user_id == user_id,
            ModerationBlockRow.text_hash == text_hash(text, moderator.hash_key),
            ModerationBlockRow.created_at >= since,
        )
        .order_by(ModerationBlockRow.created_at.desc())
        .limit(1)
    )


async def screen_comment(
    session: AsyncSession,
    moderator: Moderator,
    user_id: UUID,
    text: str,
    prejudged: Prejudged,
) -> Judgement:
    """Raises a 422 Problem if the comment is blocked. Commits first, so that the block
    is kept: the request is rolled back by the error. The classifier was called before
    (`prejudge`): this only reads and writes our own tables."""
    if not moderator.enabled:
        return Judgement(Decision("publish"), {}, scored=True)  # nothing to score later
    if prejudged.refused is not None:  # no new score, and not counted again
        raise blocked(prejudged.refused, "/text")
    judgement = prejudged.judgement or Judgement(Decision("publish"), {}, scored=False)
    if judgement.decision.tier == "block":
        reason = judgement.decision.reason or "This comment isn't allowed."
        digest = text_hash(text, moderator.hash_key)
        # Two identical comments at the same moment count once.
        await session.execute(
            select(
                func.pg_advisory_xact_lock(
                    func.hashtextextended(f"{user_id}{digest}", 0)
                )
            )
        )
        if await recent_block(session, moderator, user_id, text) is None:
            await session.execute(
                delete(ModerationBlockRow).where(
                    ModerationBlockRow.created_at < datetime.now(UTC) - BLOCK_RETENTION
                )
            )
            await session.execute(
                insert(ModerationBlockRow).values(
                    id=uuid4(),
                    user_id=user_id,
                    text_hash=digest,
                    categories=list(judgement.decision.categories),
                    reason=reason,
                )
            )
        await session.commit()
        raise blocked(reason, "/text")
    return judgement


async def judge_username(moderator: Moderator, username: str) -> Judgement:
    """The classifier call for a username: before the request takes a lock or a
    connection. Raises a 422 Problem if it is blocked: nothing is kept for a username
    that isn't taken, since a block has no user to count against."""
    if not moderator.enabled:
        return Judgement(Decision("publish"), {}, scored=True)
    judgement = await moderator.judge(username)
    if judgement.decision.tier == "block":
        reason = judgement.decision.reason or "This username isn't allowed."
        raise blocked(reason, "/username")
    return judgement


async def prejudge_comment(
    sessions: async_sessionmaker[AsyncSession],
    moderator: Moderator,
    user_id: UUID,
    post_id: UUID,
    text: str,
    post_exists: Callable[[AsyncSession, UUID], Awaitable[bool]],
) -> Prejudged:
    """The slow part of screening, done before the request locks anything or holds a
    connection: a short read-only session (closed before the network call) looks for an
    identical recent block, and for the post; then the classifier is called."""
    if not moderator.enabled:
        return Prejudged()
    async with sessions() as session:
        earlier = await recent_block(session, moderator, user_id, text)
        exists = earlier is not None or await post_exists(session, post_id)
    if earlier is not None:
        return Prejudged(refused=earlier)
    if not exists:  # a 404 follows: the text isn't sent anywhere
        return Prejudged()
    return Prejudged(await moderator.judge(text))


async def record(
    session: AsyncSession,
    target: Target,
    target_id: UUID,
    user_id: UUID,
    judgement: Judgement,
) -> None:
    """Queue a published text for the admin, or mark it to be scored later."""
    if judgement.decision.tier == "queue":
        tier = "queue"
    elif not judgement.scored:
        tier = "pending"
    else:
        return
    await session.execute(
        insert(ModerationItemRow)
        .values(
            id=uuid4(),
            target_type=target,
            target_id=target_id,
            user_id=user_id,
            tier=tier,
            scores=dict(judgement.scores),
            would_block=False,
            scored_at=datetime.now(UTC) if judgement.scored else None,
        )
        .on_conflict_do_update(
            index_elements=["target_type", "target_id"],
            set_={
                "tier": tier,
                "scores": dict(judgement.scores),
                "would_block": False,
                "scored_at": datetime.now(UTC) if judgement.scored else None,
            },
        )
    )


async def rescore_pending(
    sessions: async_sessionmaker[AsyncSession], moderator: Moderator, limit: int = 100
) -> int:
    """Score what was published while the classifier was down. Returns how many it
    scored; stops at the first failure (still down). A text that turns out to be over a
    block threshold stays up but goes first in the queue (`would_block`): hiding it is
    the admin's decision. No lock or transaction is held during the classifier call."""
    if not moderator.enabled:
        return 0
    done = 0
    while done < limit:
        async with sessions() as session:
            item = (
                await session.execute(
                    select(ModerationItemRow)
                    .where(ModerationItemRow.tier == "pending")
                    .order_by(ModerationItemRow.created_at)
                    .limit(1)
                )
            ).scalar_one_or_none()
            if item is None:
                return done
            text = await _text_of(session, item)
            item_id = item.id
        judgement = await moderator.judge(text) if text is not None else None
        if judgement is not None and not judgement.scored:
            return done
        async with sessions() as session:
            pending = (
                ModerationItemRow.id == item_id,
                ModerationItemRow.tier == "pending",
            )
            if judgement is None or judgement.decision.tier == "publish":
                await session.execute(delete(ModerationItemRow).where(*pending))
            else:
                await session.execute(
                    update(ModerationItemRow)
                    .where(*pending)
                    .values(
                        tier="queue",
                        scores=dict(judgement.scores),
                        would_block=judgement.decision.tier == "block",
                        scored_at=datetime.now(UTC),
                    )
                )
            await session.commit()
        done += 1
    return done


async def _text_of(session: AsyncSession, item: ModerationItemRow) -> str | None:
    if item.target_type == "comment":
        return await session.scalar(
            select(CommentRow.text).where(
                CommentRow.id == item.target_id, CommentRow.deleted_at.is_(None)
            )
        )
    return await session.scalar(
        select(UserRow.username).where(UserRow.id == item.target_id)
    )


async def count_items(session: AsyncSession, tier: str) -> int:
    """For tests and the admin."""
    return int(
        await session.scalar(
            select(func.count())
            .select_from(ModerationItemRow)
            .where(ModerationItemRow.tier == tier)
        )
        or 0
    )


__all__ = [
    "Judgement",
    "Moderator",
    "Prejudged",
    "blocked",
    "count_items",
    "judge_username",
    "prejudge_comment",
    "record",
    "rescore_pending",
    "screen_comment",
    "text_hash",
]
