"""Whether a moderator's sanction is in force (ADR 0023). Shared by the request
dependencies, which refuse what a banned or muted account may not do."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, and_, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from platform_api.problems import account_banned, muted
from platform_api.tables import RestrictionRow


def _in_force(user_id: UUID, kind: str) -> ColumnElement[bool]:
    return and_(
        RestrictionRow.user_id == user_id,
        RestrictionRow.kind == kind,
        RestrictionRow.lifted_at.is_(None),
    )


async def is_banned(session: AsyncSession, user_id: UUID) -> bool:
    return bool(
        await session.scalar(select(exists().where(_in_force(user_id, "banned"))))
    )


async def refuse_banned(session: AsyncSession, user_id: UUID) -> None:
    if await is_banned(session, user_id):
        raise account_banned()


async def muted_until(session: AsyncSession, user_id: UUID) -> datetime | None:
    return await session.scalar(
        select(func.max(RestrictionRow.ends_at)).where(
            _in_force(user_id, "muted"), RestrictionRow.ends_at > func.now()
        )
    )


async def refuse_muted(session: AsyncSession, user_id: UUID) -> None:
    until = await muted_until(session, user_id)
    if until is not None:
        raise muted(until)
