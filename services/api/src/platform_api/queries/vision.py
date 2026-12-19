"""Who may send a voice note, and how many (ADR 0063): whoever may send a spawn form, 5 a
day. What is kept is that a note was sent, by whom and when, for a day: no audio, no text."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from platform_api.confirmation import refuse_unconfirmed
from platform_api.problems import (
    rate_limited,
    spawn_limit_reached,
    spawner_code_required,
    spawns_paused,
)
from platform_api.queries import spawners
from platform_api.queries.spawn import spawns_enabled
from platform_api.restrictions import refuse_banned, refuse_muted
from platform_api.settings import Settings
from platform_api.tables import VisionUseRow

PER_DAY = 5
"""The contract says 5."""
DAY = timedelta(hours=24)


async def admit(session: AsyncSession, user_id: UUID, settings: Settings) -> int:
    """Refuse who may not spawn, then count this note against the day. Returns how many
    are left after it. The caller commits before the paid call."""
    await refuse_banned(session, user_id)
    await refuse_muted(session, user_id)
    await refuse_unconfirmed(session, user_id, settings)
    is_spawner, left = await spawners.spawns_left(session, user_id)
    if not is_spawner:
        raise spawner_code_required()
    if settings.spawns_paused or not await spawns_enabled(session):
        raise spawns_paused()
    if left < 1:
        raise spawn_limit_reached()
    # One at a time per account, or two notes sent together would both see the last one.
    await session.execute(
        select(
            func.pg_advisory_xact_lock(func.hashtextextended(f"vision:{user_id}", 0))
        )
    )
    now = datetime.now(UTC)
    sent = list(
        await session.scalars(
            select(VisionUseRow.created_at)
            .where(VisionUseRow.user_id == user_id, VisionUseRow.created_at > now - DAY)
            .order_by(VisionUseRow.created_at)
        )
    )
    if len(sent) >= PER_DAY:
        frees = sent[len(sent) - PER_DAY] + DAY
        raise rate_limited(max(1, int((frees - now).total_seconds()) + 1))
    await session.execute(insert(VisionUseRow).values(id=uuid4(), user_id=user_id))
    return PER_DAY - len(sent) - 1
