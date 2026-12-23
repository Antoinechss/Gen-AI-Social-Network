"""The hourly sweep: accounts that never confirmed their email go (ADR 0060), and so do old
codes, and old anonymous events and views are summed up and deleted (ADR 0061), and the
devices accounts haven't signed in on for 12 months are forgotten (ADR 0073)."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select

from platform_api.context import Services
from platform_api.queries import accounts, retention
from platform_api.tables import (
    AccountDeviceRow,
    EmailCodeRow,
    EmailEventRow,
    UserCredentialsRow,
    UserRow,
    VisionUseRow,
)

logger = logging.getLogger("platform_api.expiry")
BATCH = 100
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
        await session.commit()
    await retention.sweep(services)
    return erased
