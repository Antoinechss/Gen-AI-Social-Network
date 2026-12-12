"""The pipeline: judge, decide, and keep what an admin should see.

Comments and usernames are judged before they show. Code rules first (private data: free,
and they work when the judge is down), then the judge: Claude Haiku with our written
policy, in services/agents. A block is refused with a short reason (a 422 on the text).
A queue verdict publishes at once and records an item. If the judge is down, the text
publishes (fail open), an item is recorded as 'pending', and `rescore_pending` judges it
later. Only categories are kept, never the text.
"""

import hashlib
import hmac
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from platform_api.moderation.classifier import Classifier, ClassifierDown, Kind
from platform_api.moderation.rules import private_data
from platform_api.moderation.verdict import Verdict
from platform_api.problems import (
    Problem,
    moderation_unavailable,
    spawn_blocked,
    validation_failed,
)
from platform_api.tables import (
    CommentRow,
    ModerationBlockRow,
    ModerationItemRow,
    UserRow,
)

Target = Literal["comment", "username"]
LINK = re.compile(
    r"https?://|www\.|\b[\w-]+\.(?:com|net|org|io|app|co|fr|me|ly|gg)\b", re.IGNORECASE
)

BLOCK_RETENTION = timedelta(days=30)
"""How long a blocked comment's hash is kept (for the admin's author history, #101).
Posting it again is only refused within the retry window."""

PUBLISH = Verdict("publish")


@dataclass(frozen=True)
class Judgement:
    verdict: Verdict
    scored: bool
    """False if the judge was down: only the code rules were applied."""


@dataclass(frozen=True)
class Moderator:
    """Shared by every request. `classifier` is None when moderation is off."""

    classifier: Classifier | None
    retry_window: timedelta = timedelta(minutes=10)
    hash_key: bytes = b""
    """Secret for the hash of blocked texts: without it a short blocked text (a phone
    number) could be recovered from its hash."""

    @property
    def enabled(self) -> bool:
        return self.classifier is not None

    async def judge(self, text: str, kind: Kind) -> Judgement:
        if (rule := private_data(text)) is not None:
            return Judgement(rule, scored=True)  # code first: free, and always there
        if self.classifier is None:
            return Judgement(PUBLISH, scored=True)
        try:
            return Judgement(await self.classifier.judge(text, kind), scored=True)
        except ClassifierDown:
            return Judgement(PUBLISH, scored=False)


def text_hash(text: str, key: bytes = b"") -> str:
    """The same for a comment posted again with other spacing or capitals. Keyed."""
    normal = re.sub(r"\s+", " ", text.casefold()).strip()
    return hmac.new(key, normal.encode(), hashlib.sha256).hexdigest()


def blocked(reason: str, pointer: str) -> Problem:
    return validation_failed((pointer, reason))


@dataclass(frozen=True)
class Prejudged:
    """What `prejudge_comment` found before the request took any lock."""

    judgement: Judgement | None = None
    """None: not judged (moderation is off, the post doesn't exist, or the caller isn't
    a user): judged later if it publishes."""
    refused: str | None = None
    """The reason of an identical comment blocked within the retry window."""


async def recent_block(
    session: AsyncSession, moderator: Moderator, user_id: UUID, text: str
) -> str | None:
    since = datetime.now(UTC) - moderator.retry_window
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


async def prejudge_comment(
    sessions: async_sessionmaker[AsyncSession],
    moderator: Moderator,
    user_id: UUID,
    post_id: UUID,
    text: str,
    post_exists: Callable[[AsyncSession, UUID], Awaitable[bool]],
) -> Prejudged:
    """The slow part, done before the request locks anything or holds a connection: a
    short read-only session (closed before the call) looks for an identical recent block
    and for the post; then the judge is asked."""
    if not moderator.enabled:
        return Prejudged()
    async with sessions() as session:
        earlier = await recent_block(session, moderator, user_id, text)
        exists = bool(earlier) or await post_exists(session, post_id)
    if earlier is not None:
        return Prejudged(refused=earlier)
    if not exists:  # a 404 follows: the text isn't sent anywhere
        return Prejudged()
    return Prejudged(await moderator.judge(text, "comment"))


async def screen_comment(
    session: AsyncSession,
    moderator: Moderator,
    user_id: UUID,
    text: str,
    prejudged: Prejudged,
) -> Judgement:
    """Raises a 422 Problem if the comment is blocked. Commits first, so that the block
    is kept: the request is rolled back by the error. The judge was asked before: this
    only reads and writes our own tables."""
    if not moderator.enabled:
        return Judgement(PUBLISH, scored=True)  # nothing to score later
    if prejudged.refused is not None:  # no new call, and not counted again
        raise blocked(prejudged.refused, "/text")
    judgement = prejudged.judgement or Judgement(PUBLISH, scored=False)
    verdict = judgement.verdict
    if verdict.tier == "block":
        reason = verdict.reason  # fixed text for its category, never the model's own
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
                    categories=list(verdict.categories),
                    reason=reason,
                )
            )
        await session.commit()
        raise blocked(reason, "/text")
    return judgement


def refuse_private_data(text: str) -> None:
    """The code rules on a spawn form: free, and always there. A 422 `spawn_blocked`."""
    if (rule := private_data(text)) is not None:
        raise spawn_blocked(rule.reason)


async def judge_spawn_form(moderator: Moderator, text: str) -> Verdict:
    """The judge for a spawn form (ADR 0038): before the request takes a lock or a
    connection, and failing CLOSED. A judge that is off or doesn't answer is a 503
    `moderation_unavailable`: the form was not judged, which is not a refusal. Otherwise the
    verdict, whatever it is: see `spawn_refusal`."""
    if moderator.classifier is None:
        raise moderation_unavailable()
    try:
        return await moderator.classifier.judge(text, "spawn")
    except ClassifierDown:
        raise moderation_unavailable() from None


def spawn_refusal(verdict: Verdict) -> Problem | None:
    """Only a clear `publish` makes a genial. A block is a 422 `spawn_blocked` with the
    fixed sentence of its category; a queue would need a person to look, which nobody
    does for a form, so it is refused too."""
    if verdict.tier == "publish":
        return None
    if verdict.tier == "queue":
        why = f" {verdict.reason}" if verdict.categories else ""
        return spawn_blocked(f"This needs a moderator's look first.{why}")
    return spawn_blocked(verdict.reason)


async def judge_username(moderator: Moderator, username: str) -> Judgement:
    """The judge for a username: before the request takes a lock or a connection. Raises
    a 422 Problem if it is blocked: nothing is kept for a username that isn't taken,
    since a block has no user to count against."""
    if not moderator.enabled:
        return Judgement(PUBLISH, scored=True)
    judgement = await moderator.judge(username, "username")
    if judgement.verdict.tier == "block":
        reason = judgement.verdict.reason
        raise blocked(reason, "/username")
    return judgement


async def record(
    session: AsyncSession,
    target: Target,
    target_id: UUID,
    user_id: UUID,
    judgement: Judgement,
) -> None:
    """Queue a published text for the admin, or mark it to be judged later."""
    if judgement.verdict.tier == "queue":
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
            categories=list(judgement.verdict.categories),
            would_block=False,
            scored_at=datetime.now(UTC) if judgement.scored else None,
        )
        .on_conflict_do_update(
            index_elements=["target_type", "target_id"],
            set_={
                "tier": tier,
                "categories": list(judgement.verdict.categories),
                "would_block": False,
                "scored_at": datetime.now(UTC) if judgement.scored else None,
            },
        )
    )


async def rescore_pending(
    sessions: async_sessionmaker[AsyncSession], moderator: Moderator, limit: int = 100
) -> int:
    """Judge what was published while the judge was down. Returns how many it judged;
    stops at the first failure (still down). A text that turns out to be a block stays up
    but goes first in the queue (`would_block`): hiding it is the admin's decision. No
    lock or transaction is held during the call."""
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
            item_id, kind = item.id, item.target_type
        judgement = (
            await moderator.judge(text, "comment" if kind == "comment" else "username")
            if text is not None
            else None
        )
        if judgement is not None and not judgement.scored:
            return done
        async with sessions() as session:
            pending = (
                ModerationItemRow.id == item_id,
                ModerationItemRow.tier == "pending",
            )
            if judgement is None or judgement.verdict.tier == "publish":
                await session.execute(delete(ModerationItemRow).where(*pending))
            else:
                await session.execute(
                    update(ModerationItemRow)
                    .where(*pending)
                    .values(
                        tier="queue",
                        categories=list(judgement.verdict.categories),
                        would_block=judgement.verdict.tier == "block",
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
