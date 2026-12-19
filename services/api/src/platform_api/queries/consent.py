"""AI consent (contract 0.31.0): a dated history of given and withdrawn, the latest of which
holds. The server records it and refuses nothing over it: the app asks."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from platform_api import schemas
from platform_api.context import UserContext
from platform_api.tables import AiConsentEventRow


async def current(session: AsyncSession, user_id: UUID) -> schemas.AiConsent | None:
    latest = await session.scalar(
        select(AiConsentEventRow)
        .where(AiConsentEventRow.user_id == user_id)
        .order_by(AiConsentEventRow.created_at.desc(), AiConsentEventRow.id)
        .limit(1)
    )
    if latest is None or not latest.given:
        return None
    return schemas.AiConsent(version=latest.version, agreed_at=latest.created_at)


def _record(ctx: UserContext, version: int, given: bool) -> datetime:
    """The time is taken now, under the account's lock: not when the request began."""
    now = datetime.now(UTC)
    ctx.session.add(
        AiConsentEventRow(
            id=uuid4(), user_id=ctx.me, version=version, given=given, created_at=now
        )
    )
    return now


async def give(ctx: UserContext, version: int) -> schemas.AiConsent:
    """The same version again keeps its first date."""
    ctx.limit("ai_consent")
    held = await current(ctx.session, ctx.me)
    if held is not None and held.version == version:
        return held
    return schemas.AiConsent(version=version, agreed_at=_record(ctx, version, True))


async def withdraw(ctx: UserContext) -> None:
    ctx.limit("ai_consent")
    held = await current(ctx.session, ctx.me)
    if held is not None:
        _record(ctx, held.version, False)
