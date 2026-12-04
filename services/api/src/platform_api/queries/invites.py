"""Invite codes (docs/plans/invite-codes.md): while API_SIGNUP_MODE is `invite`, one
code makes one account. Only a hash of a code is stored; the admin tool makes them
(services/agents, admin/invites.py, which hashes them the same way)."""

import hashlib
from uuid import UUID

from sqlalchemy import ColumnElement, and_, exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from platform_api.problems import invite_invalid
from platform_api.tables import InviteCodeRow


def code_hash(code: str) -> bytes:
    """Case, spaces and dashes don't matter. Fast on purpose: codes are random, single
    use and short lived."""
    plain = "".join(c for c in code.upper() if c.isalnum())
    return hashlib.sha256(plain.encode(errors="surrogatepass")).digest()


def _usable(code: str) -> ColumnElement[bool]:
    return and_(
        InviteCodeRow.code_hash == code_hash(code),
        InviteCodeRow.used_at.is_(None),
        InviteCodeRow.revoked_at.is_(None),
        InviteCodeRow.expires_at > func.now(),
    )


async def require_usable(session: AsyncSession, code: str | None) -> None:
    """A first look, before anything is paid for. Takes nothing."""
    if not code or not await session.scalar(select(exists().where(_usable(code)))):
        raise invite_invalid()


async def take(session: AsyncSession, code: str | None, user_id: UUID) -> None:
    """Uses the code for this account, in the sign-up's own transaction: one conditional
    update, so two sign-ups can't share it, and a failed sign-up leaves it unused."""
    taken = None
    if code:
        taken = await session.scalar(
            update(InviteCodeRow)
            .where(_usable(code))
            .values(used_at=func.now(), used_by=user_id)
            .returning(InviteCodeRow.id)
            .execution_options(synchronize_session=False)
        )
    if taken is None:
        raise invite_invalid()
