"""Invite codes for sign-up during the closed alpha (docs/plans/invite-codes.md): one
code per tester, one use, 30 days, revocable. A code is shown once, when it is made;
only its hash is stored, computed as services/api does (queries/invites.py)."""

import hashlib
import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Protocol
from uuid import UUID, uuid4

from sqlalchemy import select

from genai_social.admin.moderation import ModerationError, ReasonRequired
from genai_social.db.api_tables import InviteCodeRow, UserRow
from genai_social.db.engine import Sessions

ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"
"""No 0, 1, I, L, O or U: read aloud or typed without mistakes."""
LENGTH = 10
LIFETIME = timedelta(days=30)
MAX_AT_ONCE = 50
MAX_LABEL = 60
LIST_LIMIT = 500

State = Literal["unused", "used", "revoked", "expired"]


def new_code() -> str:
    plain = "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
    return f"{plain[:5]}-{plain[5:]}"


def code_hash(code: str) -> bytes:
    plain = "".join(c for c in code.upper() if c.isalnum())
    return hashlib.sha256(plain.encode(errors="surrogatepass")).digest()


@dataclass(frozen=True)
class Invite:
    id: UUID
    last4: str
    label: str
    state: State
    expires_at: datetime
    used_by: str | None
    """The account's username; None once it is erased."""
    used_at: datetime | None
    created_at: datetime


@dataclass(frozen=True)
class NewCode:
    label: str
    code: str


class InviteStore(Protocol):
    async def invites(self, now: datetime) -> list[Invite]: ...

    async def create(
        self, labels: Sequence[str], by: str, now: datetime
    ) -> list[NewCode]: ...

    async def revoke(self, invite_id: UUID, by: str, now: datetime) -> None: ...


def _labels(labels: Sequence[str]) -> list[str]:
    wanted = [label.strip() for label in labels if label.strip()]
    if not wanted:
        raise ReasonRequired("Write a label, one line for each code.")
    if len(wanted) > MAX_AT_ONCE:
        raise ReasonRequired(f"At most {MAX_AT_ONCE} codes at once.")
    if any(len(label) > MAX_LABEL for label in wanted):
        raise ReasonRequired(f"Keep each label under {MAX_LABEL} characters.")
    if any("@" in label for label in wanted):
        raise ReasonRequired("No email addresses in labels: they are kept.")
    return wanted


class PostgresInviteStore:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def invites(self, now: datetime) -> list[Invite]:
        query = (
            select(InviteCodeRow, UserRow.username)
            .outerjoin(UserRow, UserRow.id == InviteCodeRow.used_by)
            .order_by(InviteCodeRow.created_at.desc(), InviteCodeRow.label)
            .limit(LIST_LIMIT)
        )
        async with self._sessions() as session:
            rows = (await session.execute(query)).all()
        found = []
        for row, username in rows:
            state: State = "unused"
            if row.used_at is not None:
                state = "used"
            elif row.revoked_at is not None:
                state = "revoked"
            elif row.expires_at <= now:
                state = "expired"
            found.append(
                Invite(
                    row.id,
                    row.last4,
                    row.label,
                    state,
                    row.expires_at,
                    username,
                    row.used_at,
                    row.created_at,
                )
            )
        return found

    async def create(
        self, labels: Sequence[str], by: str, now: datetime
    ) -> list[NewCode]:
        made = [NewCode(label, new_code()) for label in _labels(labels)]
        async with self._sessions.begin() as session:
            session.add_all(
                InviteCodeRow(
                    id=uuid4(),
                    code_hash=code_hash(new.code),
                    last4=new.code[-4:],
                    label=new.label,
                    expires_at=now + LIFETIME,
                    created_by=by,
                    created_at=now,
                )
                for new in made
            )
        return made

    async def revoke(self, invite_id: UUID, by: str, now: datetime) -> None:
        async with self._sessions.begin() as session:
            row = await session.get(InviteCodeRow, invite_id, with_for_update=True)
            if row is None or row.used_at is not None or row.revoked_at is not None:
                raise ModerationError("This code is already used, revoked or gone.")
            row.revoked_at = now
            row.revoked_by = by
