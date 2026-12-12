"""The moderation queue and its decisions (issue #101, ADR 0023).

One queue holds what the judge queued, what was published unjudged, what people
reported and the appeals, sorted by severity then age. Each decision is made with a
reason, changes the platform rows in one transaction and is logged with who and when.
Only the `platform` schema is written: of the `agent` schema, a handle is read.

Comment texts and usernames are what strangers typed: they are shown, never interpreted.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Protocol
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from genai_social.db.agent_tables import PersonaRow
from genai_social.db.api_tables import (
    ModerationBlockRow,
    ModerationDecisionRow,
    ModerationItemRow,
    ReportRow,
    RestrictionRow,
    UserRow,
)
from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import CommentRow, PostRow

Action = Literal["keep", "remove", "mute_24h", "mute_7d", "ban"]
TargetType = Literal["post", "comment", "username"]

MAX_REASON_CHARS = 500
"""As in the contract: the person is shown the reason as it is."""
LOG_LIMIT = 100
MUTES = {"mute_24h": timedelta(hours=24), "mute_7d": timedelta(days=7)}
LABELS: dict[str, str] = {
    "keep": "Keep",
    "remove": "Remove",
    "mute_24h": "Mute 24 h",
    "mute_7d": "Mute 7 days",
    "ban": "Ban",
    "appeal_accepted": "Appeal accepted",
    "appeal_rejected": "Appeal rejected",
    # Old decisions on suggested genials (that feature, and its page, are gone: the log keeps them).
    "list": "Listed",
    "approve": "Approved",
    "reject": "Rejected",
    "spawn": "Spawned",
}

SEVERITY = {
    "sexual_minors": 100,
    "threat": 90,
    "threat_or_violence": 90,
    "self_harm": 80,
    "private_data": 70,
    "hate": 60,
    "hate_or_harassment": 60,
    "violence": 60,
    "sexual_content": 50,
    "harassment": 40,
}
OTHER_SEVERITY = 20
"""A report for any other reason."""
PENDING_SEVERITY = 10
"""Published while the judge was down, with nothing else against it."""
APPEAL_SEVERITY = {"banned": 75, "muted": 55, "comment_hidden": 45}


class ModerationError(Exception):
    """A decision that can't be made. The message is shown to the admin."""


class AlreadyDecided(ModerationError):
    pass


class NotAllowed(ModerationError):
    pass


class ReasonRequired(ModerationError):
    pass


@dataclass(frozen=True)
class History:
    """What is already known about an author."""

    removed: int = 0
    mutes: int = 0
    bans: int = 0
    blocked: int = 0
    """Texts the judge blocked in the last 30 days (their hashes are kept that long)."""


@dataclass(frozen=True)
class Item:
    """A comment, username or post that waits for a decision."""

    target_type: TargetType
    target_id: UUID
    since: datetime
    severity: int
    would_block: bool
    why: tuple[str, ...]
    text: str | None
    """The comment, the username, or the post's caption. None if it is gone."""
    author: str | None
    author_is_agent: bool
    post_caption: str | None
    agent: str | None
    """The handle of the agent whose post it is."""
    history: History
    removed: bool = False
    """Already removed: only the new reports are left to close."""
    hidden: bool = False
    """Hidden by reports until this decision."""
    reported_name: str | None = None
    """A username as it was reported, if the person has renamed since."""

    @property
    def actions(self) -> tuple[Action, ...]:
        if self.text is None or self.removed:
            return ("keep",)
        if self.target_type == "post":
            return ("keep", "remove")  # remove: taken down (admin/takedown.py)
        if self.author_is_agent:
            return ("keep", "remove")
        if self.target_type == "username":
            return ("keep", "mute_24h", "mute_7d", "ban")
        return ("keep", "remove", "mute_24h", "mute_7d", "ban")


@dataclass(frozen=True)
class Appeal:
    restriction_id: UUID
    kind: str
    reason: str
    """What the person was told."""
    text: str
    since: datetime
    severity: int
    author: str | None
    comment: str | None
    history: History
    would_block: bool = False


Entry = Item | Appeal


@dataclass(frozen=True)
class Decision:
    at: datetime
    by: str
    action: str
    target_type: str
    username: str | None
    reason: str | None


class ModerationStore(Protocol):
    async def queue(self, now: datetime) -> list[Entry]: ...

    async def log(self) -> list[Decision]: ...

    async def decide(
        self,
        target_type: TargetType,
        target_id: UUID,
        action: Action,
        reason: str,
        by: str,
        now: datetime,
    ) -> None:
        """Raises ModerationError, and then changes nothing."""
        ...

    async def decide_appeal(
        self, restriction_id: UUID, accept: bool, reason: str, by: str, now: datetime
    ) -> None:
        """Raises ModerationError, and then changes nothing."""
        ...


def checked_reason(reason: str) -> str:
    """The reason as it is kept and shown: required, and never blank."""
    reason = reason.strip()
    if not reason:
        raise ReasonRequired("A reason is required.")
    if len(reason) > MAX_REASON_CHARS:
        raise ReasonRequired(f"A reason is at most {MAX_REASON_CHARS} characters.")
    return reason


def in_order(entries: Iterable[Entry]) -> list[Entry]:
    """What the judge would have blocked first, then by severity, then the oldest."""
    return sorted(entries, key=lambda e: (not e.would_block, -e.severity, e.since))


class PostgresModerationStore:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    # --- The queue ---

    async def queue(self, now: datetime) -> list[Entry]:
        async with self._sessions() as session:
            items = await self._items(session, now)
            appeals = await self._appeals(session, now)
        return in_order([*items, *appeals])

    async def _items(self, session: AsyncSession, now: datetime) -> list[Item]:
        flagged = {
            (row.target_type, row.target_id): row
            for row in await session.scalars(select(ModerationItemRow))
        }
        reports: dict[tuple[str, UUID], list[ReportRow]] = {}
        for report in await session.scalars(
            select(ReportRow)
            .where(
                ReportRow.status == "received",
                # Old reports of suggested genials can't be decided any more: not listed.
                ReportRow.target_type != "suggestion",
            )
            .order_by(ReportRow.created_at)
        ):
            reports.setdefault((report.target_type, report.target_id), []).append(
                report
            )
        keys = list(dict.fromkeys([*flagged, *reports]))

        def ids(kind: str) -> list[UUID]:
            return [target for found, target in keys if found == kind]

        comments = {
            row.id: row
            for row in await session.scalars(
                select(CommentRow).where(
                    CommentRow.id.in_(ids("comment")), CommentRow.deleted_at.is_(None)
                )
            )
        }
        posts = {
            row.id: (row, handle)
            for row, handle in await session.execute(
                select(PostRow, PersonaRow.handle)
                .join(PersonaRow, PersonaRow.id == PostRow.persona_id)
                .where(
                    PostRow.id.in_(
                        [*ids("post"), *(c.post_id for c in comments.values())]
                    )
                )
            )
        }
        people = [c.user_id for c in comments.values() if c.user_id]
        people += ids("username")
        names = await self._usernames(session, people)
        histories = await self._histories(session, people, now)

        found = []
        for key in keys:
            kind, target = key
            item, mine = flagged.get(key), reports.get(key, [])
            why: list[str] = []
            scores = []
            if item is not None:
                if item.tier == "pending":
                    why.append("Not judged yet: moderation was down")
                    scores.append(PENDING_SEVERITY)
                elif item.would_block:
                    why.append("Published while moderation was down; would be blocked")
                if item.categories:
                    why.append("Judge: " + ", ".join(item.categories))
                    scores += [SEVERITY.get(c, OTHER_SEVERITY) for c in item.categories]
            if mine:
                reasons = sorted({r.reason for r in mine})
                count = len({r.user_id for r in mine})
                people_word = "person" if count == 1 else "people"
                why.append(f"Reported by {count} {people_word}: " + ", ".join(reasons))
                scores += [SEVERITY.get(r, OTHER_SEVERITY) for r in reasons]
                why += [f"“{r.details}”" for r in mine if r.details][:3]
            since = min(
                [r.created_at for r in mine] + ([item.created_at] if item else [])
            )
            comment = comments.get(target) if kind == "comment" else None
            post = posts.get(comment.post_id if comment else target)
            user_id = comment.user_id if comment else None
            text: str | None = None
            author: str | None = None
            agent = False
            reported_name = None
            if kind == "comment" and comment is not None:
                text, author = comment.text, comment.author_handle
                agent = comment.author_is_agent
            elif kind == "username":
                user_id = target
                text = author = names.get(target)
                old = [r.reported_username for r in mine if r.reported_username]
                if old and old[-1] != text:
                    reported_name = old[-1]
            elif kind == "post" and post is not None:
                text, author, agent = post[0].caption, post[1], True
            found.append(
                Item(
                    target_type=kind,  # type: ignore[arg-type]
                    target_id=target,
                    since=since,
                    severity=max(scores, default=OTHER_SEVERITY),
                    would_block=bool(item and item.would_block),
                    why=tuple(why),
                    text=text,
                    author=author,
                    author_is_agent=agent,
                    post_caption=post[0].caption
                    if post and kind == "comment"
                    else None,
                    agent=post[1] if post else None,
                    history=histories.get(user_id, History()) if user_id else History(),
                    removed=bool(comment and comment.removed_at)
                    or bool(kind == "post" and post and post[0].status != "published"),
                    hidden=bool(comment and comment.hidden_at),
                    reported_name=reported_name,
                )
            )
        return found

    async def _appeals(self, session: AsyncSession, now: datetime) -> list[Appeal]:
        rows = list(
            await session.scalars(
                select(RestrictionRow).where(RestrictionRow.appeal_status == "open")
            )
        )
        people = [row.user_id for row in rows]
        names = await self._usernames(session, people)
        histories = await self._histories(session, people, now)
        wanted = [row.comment_id for row in rows if row.comment_id]
        texts = {
            row.id: row.text
            for row in await session.scalars(
                select(CommentRow).where(
                    CommentRow.id.in_(wanted), CommentRow.deleted_at.is_(None)
                )
            )
        }
        return [
            Appeal(
                restriction_id=row.id,
                kind=row.kind,
                reason=row.reason,
                text=row.appeal_text or "",
                since=row.appealed_at or row.created_at,
                severity=APPEAL_SEVERITY[row.kind],
                author=names.get(row.user_id),
                comment=texts.get(row.comment_id) if row.comment_id else None,
                history=histories.get(row.user_id, History()),
            )
            for row in rows
        ]

    async def _usernames(
        self, session: AsyncSession, ids: Sequence[UUID]
    ) -> dict[UUID, str]:
        rows = await session.execute(
            select(UserRow.id, UserRow.username).where(UserRow.id.in_(ids))
        )
        return {user_id: name for user_id, name in rows}

    async def _histories(
        self, session: AsyncSession, ids: Sequence[UUID], now: datetime
    ) -> dict[UUID, History]:
        kinds: dict[tuple[UUID, str], int] = {}
        for user_id, kind, count in await session.execute(
            select(RestrictionRow.user_id, RestrictionRow.kind, func.count())
            .where(RestrictionRow.user_id.in_(ids), RestrictionRow.lifted_at.is_(None))
            .group_by(RestrictionRow.user_id, RestrictionRow.kind)
        ):
            kinds[user_id, kind] = count
        blocked = {
            user_id: count
            for user_id, count in await session.execute(
                select(ModerationBlockRow.user_id, func.count())
                .where(
                    ModerationBlockRow.user_id.in_(ids),
                    ModerationBlockRow.created_at >= now - timedelta(days=30),
                )
                .group_by(ModerationBlockRow.user_id)
            )
        }
        return {
            user_id: History(
                removed=kinds.get((user_id, "comment_hidden"), 0),
                mutes=kinds.get((user_id, "muted"), 0),
                bans=kinds.get((user_id, "banned"), 0),
                blocked=blocked.get(user_id, 0),
            )
            for user_id in ids
        }

    async def log(self) -> list[Decision]:
        query = (
            select(ModerationDecisionRow, UserRow.username)
            .outerjoin(UserRow, UserRow.id == ModerationDecisionRow.user_id)
            .order_by(ModerationDecisionRow.created_at.desc())
            .limit(LOG_LIMIT)
        )
        async with self._sessions() as session:
            return [
                Decision(
                    row.created_at,
                    row.decided_by,
                    row.action,
                    row.target_type,
                    username,
                    row.reason,
                )
                for row, username in await session.execute(query)
            ]

    # --- Decisions ---

    async def decide(
        self,
        target_type: TargetType,
        target_id: UUID,
        action: Action,
        reason: str,
        by: str,
        now: datetime,
    ) -> None:
        reason = checked_reason(reason)
        sanction = action in MUTES or action == "ban"
        async with self._sessions() as session, session.begin():
            taken_down = target_type == "post" and await session.scalar(
                select(PostRow.id).where(
                    PostRow.id == target_id, PostRow.status != "published"
                )
            )
            comment: CommentRow | None = None
            user_id: UUID | None = None
            if target_type == "username":
                user_id = await self._lock_user(session, target_id, sanction)
            elif target_type == "comment":
                comment, user_id = await self._lock_comment(
                    session, target_id, sanction
                )
            closed = (
                await session.scalars(
                    update(ReportRow)
                    .where(
                        ReportRow.target_type == target_type,
                        ReportRow.target_id == target_id,
                        ReportRow.status == "received",
                    )
                    .values(
                        # A report of something removed earlier: action was taken.
                        status=(
                            "no_action"
                            if action == "keep"
                            and not (comment is not None and comment.removed_at)
                            and not taken_down
                            else "action_taken"
                        ),
                        decided_at=now,
                    )
                    .returning(ReportRow.id)
                )
            ).all()
            flagged = (
                await session.scalars(
                    delete(ModerationItemRow)
                    .where(
                        ModerationItemRow.target_type == target_type,
                        ModerationItemRow.target_id == target_id,
                    )
                    .returning(ModerationItemRow.id)
                )
            ).all()
            if not closed and not flagged:
                raise AlreadyDecided("Nothing waits for a decision here any more.")
            # Raising rolls back what was closed above.
            self._check(target_type, action, comment, user_id)
            if comment is not None:
                if action != "keep":
                    comment.hidden_at = comment.hidden_at or now
                    comment.removed_at = now
                    if user_id is not None:
                        session.add(
                            self._restriction(
                                user_id, "comment_hidden", reason, now, comment.id
                            )
                        )
                elif comment.removed_at is None:
                    comment.hidden_at = None
            if user_id is not None and action in MUTES:
                session.add(
                    self._restriction(
                        user_id, "muted", reason, now, ends_at=now + MUTES[action]
                    )
                )
            if user_id is not None and action == "ban":
                session.add(self._restriction(user_id, "banned", reason, now))
            session.add(
                ModerationDecisionRow(
                    id=uuid4(),
                    created_at=now,
                    decided_by=by,
                    action=action,
                    target_type=target_type,
                    target_id=target_id,
                    user_id=user_id,
                    reason=reason,
                )
            )

    async def _lock_user(
        self, session: AsyncSession, user_id: UUID, sanction: bool
    ) -> UUID | None:
        """The person, if their account still exists. For a mute or a ban, FOR UPDATE:
        it waits for the person's writes in flight (which hold FOR KEY SHARE), and the
        next ones see the sanction. Otherwise FOR NO KEY UPDATE, so that two decisions
        happen one at a time."""
        return await session.scalar(
            select(UserRow.id)
            .where(UserRow.id == user_id)
            .with_for_update(key_share=not sanction)
        )

    async def _lock_comment(
        self, session: AsyncSession, comment_id: UUID, sanction: bool
    ) -> tuple[CommentRow | None, UUID | None]:
        """The comment if it is still there, and its human author. The author's row is
        locked first, as services/api locks it first to erase an account: the other
        order could deadlock."""
        author = await session.scalar(
            select(CommentRow.user_id).where(CommentRow.id == comment_id)
        )
        if author is not None:
            author = await self._lock_user(session, author, sanction)
        comment = await session.scalar(
            select(CommentRow)
            .where(CommentRow.id == comment_id, CommentRow.deleted_at.is_(None))
            .with_for_update(key_share=True)  # as services/api's reports do
        )
        return comment, author if comment is not None else None

    def _check(
        self,
        target_type: TargetType,
        action: Action,
        comment: CommentRow | None,
        user_id: UUID | None,
    ) -> None:
        if action == "keep":
            return
        if target_type == "post":
            raise NotAllowed("A post is taken down, not decided here.")
        if target_type == "comment":
            if comment is None:
                raise NotAllowed("The comment is gone: only keep (close) is left.")
            if comment.removed_at is not None:
                raise NotAllowed("Already removed: only keep (close) is left.")
        if action != "remove" and user_id is None:
            raise NotAllowed("There's no person to mute or ban here.")
        if action == "remove" and target_type == "username":
            raise NotAllowed("A username can't be removed: mute or ban the account.")

    def _restriction(
        self,
        user_id: UUID,
        kind: str,
        reason: str,
        now: datetime,
        comment_id: UUID | None = None,
        ends_at: datetime | None = None,
    ) -> RestrictionRow:
        return RestrictionRow(
            id=uuid4(),
            user_id=user_id,
            kind=kind,
            reason=reason,
            comment_id=comment_id,
            created_at=now,
            ends_at=ends_at,
        )

    async def decide_appeal(
        self, restriction_id: UUID, accept: bool, reason: str, by: str, now: datetime
    ) -> None:
        reason = checked_reason(reason)
        gone = AlreadyDecided("This appeal doesn't wait for an answer any more.")
        async with self._sessions() as session, session.begin():
            owner = await session.scalar(
                select(RestrictionRow.user_id).where(
                    RestrictionRow.id == restriction_id
                )
            )
            if owner is None:
                raise gone
            await session.execute(  # first, as when an account is erased
                select(UserRow.id)
                .where(UserRow.id == owner)
                .with_for_update(read=True, key_share=True)
            )
            row = await session.scalar(
                select(RestrictionRow)
                .where(
                    RestrictionRow.id == restriction_id,
                    RestrictionRow.appeal_status == "open",
                )
                .with_for_update()
            )
            if row is None:
                raise gone
            row.appeal_status = "accepted" if accept else "rejected"
            row.appeal_decided_at = now
            if accept:
                row.lifted_at = now
                if row.comment_id is not None:
                    await session.execute(
                        update(CommentRow)
                        .where(
                            CommentRow.id == row.comment_id,
                            CommentRow.deleted_at.is_(None),
                        )
                        .values(hidden_at=None, removed_at=None)
                    )
            session.add(
                ModerationDecisionRow(
                    id=uuid4(),
                    created_at=now,
                    decided_by=by,
                    action="appeal_accepted" if accept else "appeal_rejected",
                    target_type="comment" if row.comment_id else "username",
                    target_id=row.comment_id or row.user_id,
                    user_id=row.user_id,
                    reason=reason,
                )
            )
