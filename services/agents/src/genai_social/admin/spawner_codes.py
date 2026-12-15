"""Spawner codes (ADR 0048): who may spawn a genial during the alpha. The admin makes codes
(`GNL-XXXX-XXXX`, one person, once, kept in plain text because the owner sends them by hand),
revokes the unused ones, makes a user a spawner without a code, and grants extra spawns, each
with a reason. services/api redeems the codes and gates `POST /spawn/genials`."""

import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from genai_social.admin.moderation import ModerationError, ReasonRequired
from genai_social.db.api_tables import (
    SpawnerCodeRow,
    SpawnerGrantRow,
    SpawnerRow,
    UserRow,
)
from genai_social.db.engine import Sessions
from genai_social.db.spawn_tables import SpawnRow

ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"
"""No 0, 1, I, L, O or U: read aloud or typed without mistakes."""
MAX_AT_ONCE = 50
MAX_LABEL = 60
MAX_EXTRA = 20
LIST_LIMIT = 500
SPENT = ("held", "consumed")
"""The tickets that use up an allowance (services/api, queries/spawners.py)."""

State = Literal["unused", "redeemed", "revoked"]


def new_code() -> str:
    plain = "".join(secrets.choice(ALPHABET) for _ in range(8))
    return f"GNL-{plain[:4]}-{plain[4:]}"


@dataclass(frozen=True)
class SpawnerCode:
    id: UUID
    code: str
    label: str | None
    state: State
    redeemed_by: str | None
    """The account's username; None once it is erased."""
    redeemed_at: datetime | None
    created_at: datetime


@dataclass(frozen=True)
class Spawner:
    username: str
    source: str
    since: datetime
    allowance: int
    left: int
    code: str | None


class SpawnerStore(Protocol):
    async def codes(self) -> list[SpawnerCode]: ...

    async def create(
        self, labels: Sequence[str | None], by: str, now: datetime
    ) -> list[SpawnerCode]: ...

    async def revoke(self, code_id: UUID, by: str, now: datetime) -> None: ...

    async def spawners(self) -> list[Spawner]: ...

    async def make_spawner(
        self, username: str, extra: int, reason: str, by: str
    ) -> None: ...

    async def grant(self, username: str, extra: int, reason: str, by: str) -> None: ...


def _labels(labels: Sequence[str | None]) -> list[str | None]:
    wanted = [(label or "").strip() or None for label in labels]
    if not wanted:
        raise ReasonRequired("Ask for at least one code.")
    if len(wanted) > MAX_AT_ONCE:
        raise ReasonRequired(f"At most {MAX_AT_ONCE} codes at once.")
    if any(label and len(label) > MAX_LABEL for label in wanted):
        raise ReasonRequired(f"Keep each label under {MAX_LABEL} characters.")
    if any(label and "@" in label for label in wanted):
        raise ReasonRequired("No email addresses in labels: they are kept.")
    return wanted


def _reason(reason: str) -> str:
    if not reason.strip():
        raise ReasonRequired("Write why: it is kept with the grant.")
    return reason.strip()


def _extra(extra: int, *, lowest: int) -> int:
    if not lowest <= extra <= MAX_EXTRA:
        raise ReasonRequired(f"Extra spawns: from {lowest} to {MAX_EXTRA}.")
    return extra


class PostgresSpawnerStore:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def codes(self) -> list[SpawnerCode]:
        query = (
            select(SpawnerCodeRow, UserRow.username)
            .outerjoin(UserRow, UserRow.id == SpawnerCodeRow.redeemed_by)
            .order_by(SpawnerCodeRow.created_at.desc(), SpawnerCodeRow.code)
            .limit(LIST_LIMIT)
        )
        async with self._sessions() as session:
            rows = (await session.execute(query)).all()
        return [_view(row, username) for row, username in rows]

    async def create(
        self, labels: Sequence[str | None], by: str, now: datetime
    ) -> list[SpawnerCode]:
        wanted = _labels(labels)
        rows = [
            SpawnerCodeRow(
                id=uuid4(),
                code=new_code(),
                label=label,
                created_by=by,
                created_at=now,
            )
            for label in wanted
        ]
        try:
            async with self._sessions.begin() as session:
                session.add_all(rows)
        except IntegrityError as exc:  # two equal codes: 40 bits make it very unlikely
            raise ModerationError("A code came out twice. Try again.") from exc
        return [_view(row, None) for row in rows]

    async def revoke(self, code_id: UUID, by: str, now: datetime) -> None:
        async with self._sessions.begin() as session:
            row = await session.get(SpawnerCodeRow, code_id, with_for_update=True)
            if row is None or row.redeemed_at is not None or row.revoked_at is not None:
                raise ModerationError("This code is already used, revoked or gone.")
            row.revoked_at = now
            row.revoked_by = by

    async def spawners(self) -> list[Spawner]:
        spent = (
            select(SpawnRow.user_id, func.count().label("spent"))
            .where(SpawnRow.ticket.in_(SPENT))
            .group_by(SpawnRow.user_id)
            .subquery()
        )
        query = (
            select(
                UserRow.username,
                SpawnerRow,
                SpawnerCodeRow.code,
                func.coalesce(spent.c.spent, 0),
            )
            .join(SpawnerRow, SpawnerRow.user_id == UserRow.id)
            .outerjoin(SpawnerCodeRow, SpawnerCodeRow.id == SpawnerRow.code_id)
            .outerjoin(spent, spent.c.user_id == UserRow.id)
            .order_by(SpawnerRow.since.desc())
            .limit(LIST_LIMIT)
        )
        async with self._sessions() as session:
            rows = (await session.execute(query)).all()
        return [
            Spawner(
                username,
                spawner.source,
                spawner.since,
                1 + spawner.bonus,
                max(0, 1 + spawner.bonus - used),
                code,
            )
            for username, spawner, code, used in rows
        ]

    async def make_spawner(
        self, username: str, extra: int, reason: str, by: str
    ) -> None:
        reason, extra = _reason(reason), _extra(extra, lowest=0)
        async with self._sessions.begin() as session:
            user_id = await _user(session, username)
            if await session.get(SpawnerRow, user_id) is not None:
                raise ModerationError(
                    f"@{username} is already a spawner: grant extra spawns instead."
                )
            session.add(SpawnerRow(user_id=user_id, source="admin", bonus=extra))
            session.add(_grant(user_id, "spawner", extra, reason, by))

    async def grant(self, username: str, extra: int, reason: str, by: str) -> None:
        reason, extra = _reason(reason), _extra(extra, lowest=1)
        async with self._sessions.begin() as session:
            user_id = await _user(session, username)
            row = await session.get(SpawnerRow, user_id, with_for_update=True)
            if row is None:
                raise ModerationError(
                    f"@{username} is not a spawner yet: make them one first."
                )
            row.bonus += extra
            session.add(_grant(user_id, "bonus", extra, reason, by))


def _view(row: SpawnerCodeRow, username: str | None) -> SpawnerCode:
    state: State = "unused"
    if row.redeemed_at is not None:
        state = "redeemed"
    elif row.revoked_at is not None:
        state = "revoked"
    return SpawnerCode(
        row.id, row.code, row.label, state, username, row.redeemed_at, row.created_at
    )


def _grant(
    user_id: UUID, kind: str, delta: int, reason: str, by: str
) -> SpawnerGrantRow:
    return SpawnerGrantRow(
        id=uuid4(),
        user_id=user_id,
        kind=kind,
        delta=delta,
        reason=reason,
        granted_by=by,
    )


async def _user(session: AsyncSession, username: str) -> UUID:
    found = await session.scalar(
        select(UserRow.id).where(
            UserRow.username == username.strip().lstrip("@").lower()
        )
    )
    if found is None:
        raise ModerationError("No user with that username.")
    return found
