"""The pipeline: score, decide, and keep what an admin should see.

Comments and usernames are judged before they show. A block is refused with a short
reason (a 422 on the text). A queue decision publishes at once and records an item. If the
classifier is down, the text publishes (fail open), an item is recorded as 'pending', and
`rescore_pending` scores it later. Only scores are kept, never the text.
"""

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import func, select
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


def text_hash(text: str) -> str:
    """The same for a comment posted again with other spacing or capitals."""
    normal = re.sub(r"\s+", " ", text.casefold()).strip()
    return hashlib.sha256(normal.encode()).hexdigest()


def blocked(reason: str, pointer: str) -> Problem:
    return validation_failed((pointer, reason))


async def screen_comment(
    session: AsyncSession, moderator: Moderator, user_id: UUID, text: str
) -> Judgement:
    """Raises a 422 Problem if the comment is blocked. Commits first, so that the block
    is kept: the request is rolled back by the error."""
    if not moderator.enabled:
        return Judgement(Decision("publish"), {}, scored=True)  # nothing to score later
    digest = text_hash(text)
    since = datetime.now(UTC) - moderator.thresholds.retry_window
    earlier = await session.scalar(
        select(ModerationBlockRow.reason)
        .where(
            ModerationBlockRow.user_id == user_id,
            ModerationBlockRow.text_hash == digest,
            ModerationBlockRow.created_at >= since,
        )
        .order_by(ModerationBlockRow.created_at.desc())
        .limit(1)
    )
    if earlier is not None:  # blocked a moment ago: no new score, and not counted again
        raise blocked(earlier, "/text")
    judgement = await moderator.judge(text)
    if judgement.decision.tier == "block":
        reason = judgement.decision.reason or "This comment isn't allowed."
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


async def screen_username(moderator: Moderator, username: str) -> Judgement:
    """Raises a 422 Problem if it is blocked. Nothing is kept for a username that
    isn't taken: a block has no user to count against."""
    if not moderator.enabled:
        return Judgement(Decision("publish"), {}, scored=True)  # nothing to score later
    judgement = await moderator.judge(username)
    if judgement.decision.tier == "block":
        reason = judgement.decision.reason or "This username isn't allowed."
        raise blocked(reason, "/username")
    return judgement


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
        .on_conflict_do_nothing()
    )


async def rescore_pending(
    sessions: async_sessionmaker[AsyncSession], moderator: Moderator, limit: int = 100
) -> int:
    """Score what was published while the classifier was down. Returns how many it
    scored; stops at the first failure (still down). A text that turns out to be over a
    block threshold stays up but goes first in the queue (`would_block`): hiding it is
    the admin's decision."""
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
                    .with_for_update(skip_locked=True)
                )
            ).scalar_one_or_none()
            if item is None:
                return done
            text = await _text_of(session, item)
            if text is None:  # deleted since
                await session.delete(item)
                await session.commit()
                done += 1
                continue
            judgement = await moderator.judge(text)
            if not judgement.scored:
                return done
            if judgement.decision.tier == "publish":
                await session.delete(item)
            else:
                item.tier = "queue"
                item.scores = dict(judgement.scores)
                item.would_block = judgement.decision.tier == "block"
                item.scored_at = datetime.now(UTC)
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
    "blocked",
    "count_items",
    "record",
    "rescore_pending",
    "screen_comment",
    "screen_username",
    "text_hash",
]
