"""Who must confirm their email before commenting, nudging or spawning (ADR 0060)."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from platform_api.problems import email_not_confirmed
from platform_api.settings import Settings
from platform_api.tables import UserCredentialsRow


async def refuse_unconfirmed(
    session: AsyncSession, user_id: UUID, settings: Settings
) -> None:
    """Only an account that must confirm (made after confirmation came) and hasn't is
    refused. The accounts that existed before are reminded, never refused; an account
    without credentials (a test's) has nothing to confirm."""
    if not settings.require_confirmed_email:
        return
    row = (
        await session.execute(
            select(
                UserCredentialsRow.confirmation_required,
                UserCredentialsRow.email_confirmed_at,
            ).where(UserCredentialsRow.user_id == user_id)
        )
    ).one_or_none()
    if row is not None and row.confirmation_required and row.email_confirmed_at is None:
        raise email_not_confirmed()
