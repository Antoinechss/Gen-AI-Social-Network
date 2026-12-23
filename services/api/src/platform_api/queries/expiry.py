"""The hourly sweep: accounts that never confirmed their email go (ADR 0060), and so do old
codes, old anonymous events and views are summed up and deleted (ADR 0061), the devices
accounts haven't signed in on for 12 months are forgotten (ADR 0073), and moderation records
go a year after the decision (ADR 0074)."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from platform_api.context import Services
from platform_api.queries import accounts, retention
from platform_api.tables import (
    AccountDeviceRow,
    EmailCodeRow,
    EmailEventRow,
    ModerationDecisionRow,
    ReportRow,
    RestrictionRow,
    UserCredentialsRow,
    UserRow,
    VisionUseRow,
)

logger = logging.getLogger("platform_api.expiry")
BATCH = 100
MODERATION_KEPT = timedelta(days=365)
"""Reports and moderation decisions are kept a year after the decision (privacy policy)."""
DEVICES_KEPT = timedelta(days=365)
"""Which devices an account signed in on is technical data: 12 months (privacy policy)."""


async def sweep(services: Services) -> int:
    """Erase the accounts that must confirm, haven't, and are older than the limit (their
    username is free again), then the codes and counts nobody needs. Accounts that existed
    before confirmation are never erased. One account per transaction. Returns how many
    accounts went."""
    settings = services.settings
    erased = 0
    if settings.require_confirmed_email:
        cutoff = datetime.now(UTC) - timedelta(hours=settings.unconfirmed_ttl_hours)
        due = (
            select(UserRow.id)
            .join(UserCredentialsRow, UserCredentialsRow.user_id == UserRow.id)
            .where(
                UserCredentialsRow.confirmation_required.is_(True),
                UserCredentialsRow.email_confirmed_at.is_(None),
                UserRow.created_at < cutoff,
            )
            .order_by(UserRow.created_at)
            .limit(BATCH)
        )
        async with services.sessions() as session:
            ids = list(await session.scalars(due))
        for user_id in ids:
            async with services.sessions() as session:
                # Locked, and checked again: it may have confirmed meanwhile.
                still = await session.scalar(
                    due.where(UserRow.id == user_id)
                    .with_for_update(of=UserRow)
                    .limit(1)
                )
                if still is None:
                    continue
                await accounts.erase_user(session, user_id)
                await session.commit()
                erased += 1
    async with services.sessions() as session:
        await session.execute(
            delete(VisionUseRow).where(
                VisionUseRow.created_at < func.now() - timedelta(days=1)
            )
        )
        await session.execute(
            delete(EmailCodeRow).where(
                EmailCodeRow.expires_at < func.now() - timedelta(days=1)
            )
        )
        await session.execute(
            delete(AccountDeviceRow).where(
                AccountDeviceRow.last_seen_at < func.now() - DEVICES_KEPT
            )
        )
        await session.execute(
            delete(EmailEventRow).where(
                EmailEventRow.created_at < func.now() - timedelta(days=2)
            )
        )
        await forget_moderation(session)
        await session.commit()
    await retention.sweep(services)
    return erased


async def forget_moderation(session: AsyncSession) -> int:
    """Delete what moderation keeps once a year has passed since the decision (ADR 0074):
    decided reports, logged decisions, and restrictions that stopped mattering a year ago
    (a mute that ended, a lifted one, a hidden comment past its appeal). A ban in force is
    kept as long as the account: deleting it would lift it. Reports nobody decided stay
    until they are. Returns how many rows went."""
    cutoff = func.now() - MODERATION_KEPT
    gone = 0
    for statement in (
        delete(ReportRow).where(ReportRow.decided_at < cutoff),
        delete(ModerationDecisionRow).where(ModerationDecisionRow.created_at < cutoff),
        delete(RestrictionRow).where(
            or_(
                RestrictionRow.lifted_at < cutoff,
                and_(RestrictionRow.kind == "muted", RestrictionRow.ends_at < cutoff),
                and_(
                    RestrictionRow.kind == "comment_hidden",
                    RestrictionRow.created_at < cutoff,
                    RestrictionRow.appeal_status.is_distinct_from("open"),
                ),
            )
        ),
    ):
        result = await session.execute(
            statement.execution_options(synchronize_session=False)
        )
        gone += int(result.rowcount or 0)  # type: ignore[attr-defined]
    if gone:
        logger.info("deleted %d moderation records a year after their decision", gone)
    return gone
