"""The Users pages (ADR 0061): who signed up, how they use the app, and what they own.

Read-only. Nothing here reads a password, a token, a code or a session: the queries
name their columns, so none can come along. The address is shown because the owner asked
for it and the page sits behind the admin token, on the tailnet only."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from genai_social.db.agent_tables import PersonaRow
from genai_social.db.api_tables import (
    EventRow,
    GenialNudgeRow,
    ReactionRow,
    ReportRow,
    SparksLedgerRow,
    UserCredentialsRow,
    UserIdentityRow,
    UserRow,
)
from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import CommentRow

PAGE = 100
"""Users on the list: most recent sign-ups first. Search finds the others."""
RECENT = 20
"""Lines of each kind on a user's page."""
MAX_QUERY = 100

Via = Literal["email", "apple", "seeded"]


@dataclass(frozen=True)
class UserLine:
    username: str
    email: str | None
    """None for an Apple account without an address, and for a seeded user."""
    via: Via
    """How they sign in: a password, Sign in with Apple, or not at all (seeded)."""
    created_at: datetime
    confirmed: bool | None
    """None for a seeded user, who has no address to confirm."""
    existing: bool
    """An account from before confirmation: reminded, never blocked (ADR 0060)."""
    last_seen: datetime | None
    """The last app event: an open, a close or a post view. None if the app never sent one."""
    comments: int
    likes: int
    nudges: int
    genials: int
    reports: int
    """Reports they made."""
    sparks: int
    """Their balance."""


@dataclass(frozen=True)
class OwnedGenial:
    handle: str
    status: str
    archived: bool
    published_at: datetime | None


@dataclass(frozen=True)
class UserComment:
    text: str
    post_id: Any
    created_at: datetime
    deleted: bool


@dataclass(frozen=True)
class UserNudge:
    handle: str | None
    text: str
    created_at: datetime
    used_at: datetime | None


@dataclass(frozen=True)
class UserReport:
    target_type: str
    reason: str
    status: str
    created_at: datetime


@dataclass(frozen=True)
class SparksLine:
    delta: int
    reason: str
    ref: str | None
    created_at: datetime


@dataclass(frozen=True)
class UserDetail:
    line: UserLine
    genials: Sequence[OwnedGenial]
    comments: Sequence[UserComment]
    nudges: Sequence[UserNudge]
    reports: Sequence[UserReport]
    sparks_lines: Sequence[SparksLine]
    opens: int
    """App opens in the events kept."""


class UserStore(Protocol):
    async def users(self, query: str) -> Sequence[UserLine]: ...

    async def user(self, username: str) -> UserDetail | None: ...


def _like(query: str) -> str:
    """`query` as a contains-pattern: its `%` and `_` mean themselves."""
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _count(table: Any, owner: Any, *where: Any) -> Any:
    return select(func.count()).select_from(table).where(owner == UserRow.id, *where)


def _lines() -> Any:
    """One row per user, with everything a line shows, as scalar subqueries: the list is
    cut to a page before they run."""
    provider = (
        select(UserIdentityRow.provider)
        .where(UserIdentityRow.user_id == UserRow.id)
        .limit(1)
        .scalar_subquery()
    )
    identity_email = (
        select(UserIdentityRow.email)
        .where(UserIdentityRow.user_id == UserRow.id)
        .limit(1)
        .scalar_subquery()
    )
    last_seen = (
        select(func.max(EventRow.occurred_at))
        .where(EventRow.user_id == UserRow.id)
        .scalar_subquery()
    )
    sparks = (
        select(func.coalesce(func.sum(SparksLedgerRow.delta), 0))
        .where(SparksLedgerRow.user_id == UserRow.id)
        .scalar_subquery()
    )
    return (
        select(
            UserRow.username,
            UserRow.created_at,
            UserCredentialsRow.email,
            UserCredentialsRow.email_confirmed_at,
            UserCredentialsRow.confirmation_required,
            provider.label("provider"),
            identity_email.label("identity_email"),
            last_seen.label("last_seen"),
            _count(
                CommentRow.__table__,
                CommentRow.user_id,
                CommentRow.deleted_at.is_(None),
            )
            .scalar_subquery()
            .label("comments"),
            _count(
                ReactionRow.__table__, ReactionRow.user_id, ReactionRow.type == "like"
            )
            .scalar_subquery()
            .label("likes"),
            _count(GenialNudgeRow.__table__, GenialNudgeRow.user_id)
            .scalar_subquery()
            .label("nudges"),
            _count(PersonaRow.__table__, PersonaRow.owner_user_id)
            .scalar_subquery()
            .label("genials"),
            _count(ReportRow.__table__, ReportRow.user_id)
            .scalar_subquery()
            .label("reports"),
            sparks.label("sparks"),
        )
        .select_from(UserRow)
        .outerjoin(UserCredentialsRow, UserCredentialsRow.user_id == UserRow.id)
    )


def _line(row: Any) -> UserLine:
    if row.email is not None:
        via: Via = "email"
        email = row.email
        confirmed: bool | None = row.email_confirmed_at is not None
    elif row.provider == "apple":
        via, email, confirmed = "apple", row.identity_email, True
    else:
        via, email, confirmed = "seeded", None, None
    return UserLine(
        username=row.username,
        email=email,
        via=via,
        created_at=row.created_at,
        confirmed=confirmed,
        existing=row.confirmation_required is False,
        last_seen=row.last_seen,
        comments=int(row.comments),
        likes=int(row.likes),
        nudges=int(row.nudges),
        genials=int(row.genials),
        reports=int(row.reports),
        sparks=int(row.sparks),
    )


class PostgresUserStore:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def users(self, query: str) -> Sequence[UserLine]:
        query = query.strip()[:MAX_QUERY]
        stmt = _lines()
        if query:
            pattern = _like(query.lower())
            stmt = stmt.where(
                UserRow.username.ilike(pattern, escape="\\")
                | UserCredentialsRow.email.ilike(pattern, escape="\\")
            )
        stmt = stmt.order_by(UserRow.created_at.desc(), UserRow.username).limit(PAGE)
        async with self._sessions() as session:
            return [_line(row) for row in await session.execute(stmt)]

    async def user(self, username: str) -> UserDetail | None:
        async with self._sessions() as session:
            row = (
                await session.execute(_lines().where(UserRow.username == username))
            ).first()
            if row is None:
                return None
            user_id = await session.scalar(
                select(UserRow.id).where(UserRow.username == username)
            )
            return UserDetail(
                line=_line(row),
                genials=await self._genials(session, user_id),
                comments=await self._comments(session, user_id),
                nudges=await self._nudges(session, user_id),
                reports=await self._reports(session, user_id),
                sparks_lines=await self._sparks(session, user_id),
                opens=int(
                    await session.scalar(
                        select(func.count())
                        .select_from(EventRow)
                        .where(EventRow.user_id == user_id, EventRow.kind == "app_open")
                    )
                    or 0
                ),
            )

    @staticmethod
    async def _genials(session: AsyncSession, user_id: Any) -> list[OwnedGenial]:
        rows = await session.execute(
            select(
                PersonaRow.handle,
                PersonaRow.status,
                PersonaRow.archived_at,
                PersonaRow.published_at,
            )
            .where(PersonaRow.owner_user_id == user_id)
            .order_by(PersonaRow.created_at.desc())
        )
        return [OwnedGenial(h, s, a is not None, p) for h, s, a, p in rows]

    @staticmethod
    async def _comments(session: AsyncSession, user_id: Any) -> list[UserComment]:
        rows = await session.execute(
            select(
                CommentRow.text,
                CommentRow.post_id,
                CommentRow.created_at,
                CommentRow.deleted_at,
            )
            .where(CommentRow.user_id == user_id)
            .order_by(CommentRow.created_at.desc())
            .limit(RECENT)
        )
        return [UserComment(t, p, c, d is not None) for t, p, c, d in rows]

    @staticmethod
    async def _nudges(session: AsyncSession, user_id: Any) -> list[UserNudge]:
        rows = await session.execute(
            select(
                PersonaRow.handle,
                GenialNudgeRow.text,
                GenialNudgeRow.created_at,
                GenialNudgeRow.used_at,
            )
            .select_from(GenialNudgeRow)
            .outerjoin(PersonaRow, PersonaRow.id == GenialNudgeRow.persona_id)
            .where(GenialNudgeRow.user_id == user_id)
            .order_by(GenialNudgeRow.created_at.desc())
            .limit(RECENT)
        )
        return [UserNudge(h, t, c, u) for h, t, c, u in rows]

    @staticmethod
    async def _reports(session: AsyncSession, user_id: Any) -> list[UserReport]:
        rows = await session.execute(
            select(
                ReportRow.target_type,
                ReportRow.reason,
                ReportRow.status,
                ReportRow.created_at,
            )
            .where(ReportRow.user_id == user_id)
            .order_by(ReportRow.created_at.desc())
            .limit(RECENT)
        )
        return [UserReport(t, r, s, c) for t, r, s, c in rows]

    @staticmethod
    async def _sparks(session: AsyncSession, user_id: Any) -> list[SparksLine]:
        rows = await session.execute(
            select(
                SparksLedgerRow.delta,
                SparksLedgerRow.reason,
                SparksLedgerRow.ref,
                SparksLedgerRow.created_at,
            )
            .where(SparksLedgerRow.user_id == user_id)
            .order_by(SparksLedgerRow.created_at.desc())
            .limit(RECENT)
        )
        return [SparksLine(d, r, f, c) for d, r, f, c in rows]
