"""What moderators did to the caller, and their appeals (issue #101)."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select

from platform_api import schemas
from platform_api.context import UserContext
from platform_api.pagination import PageParams, page_by_time
from platform_api.problems import Problem, not_found
from platform_api.tables import RestrictionRow

APPEAL_WINDOW = timedelta(days=30)
"""How long a removed comment can be appealed: services/agents then erases its text."""


def _appeal_until(row: RestrictionRow) -> datetime | None:
    if row.kind != "comment_hidden":
        return None
    return row.created_at + APPEAL_WINDOW


def _appeal(row: RestrictionRow) -> schemas.Appeal | None:
    if row.appeal_status is None or row.appealed_at is None:
        return None
    return schemas.Appeal(
        status=row.appeal_status,  # type: ignore[arg-type]
        created_at=row.appealed_at,
        decided_at=row.appeal_decided_at,
    )


def _restriction(row: RestrictionRow) -> schemas.Restriction:
    return schemas.Restriction(
        id=row.id,
        kind=row.kind,  # type: ignore[arg-type]
        reason=row.reason,
        comment_id=row.comment_id,
        created_at=row.created_at,
        ends_at=row.ends_at,
        appeal=_appeal(row),
        appeal_until=_appeal_until(row),
    )


async def list_mine(
    ctx: UserContext, page: PageParams
) -> schemas.Page[schemas.Restriction]:
    rows, next_cursor = await page_by_time(
        ctx.session,
        select(RestrictionRow).where(RestrictionRow.user_id == ctx.me),
        RestrictionRow.created_at,
        RestrictionRow.id,
        page,
    )
    return schemas.Page(
        items=[_restriction(row[0]) for row in rows], next_cursor=next_cursor
    )


async def appeal(
    ctx: UserContext, restriction_id: UUID, request: schemas.AppealRequest
) -> schemas.Appeal:
    # Locked: of two appeals at once, one is the first.
    row = await ctx.session.scalar(
        select(RestrictionRow)
        .where(RestrictionRow.id == restriction_id, RestrictionRow.user_id == ctx.me)
        .with_for_update()
    )
    if row is None:
        raise not_found("No restriction with this id.")
    if row.appeal_status is not None:
        raise Problem(
            409,
            "already_appealed",
            "Already appealed",
            "Each restriction can be appealed once.",
        )
    until = _appeal_until(row)
    if until is not None and datetime.now(UTC) > until:
        raise Problem(
            409,
            "appeal_window_closed",
            "Too late to appeal",
            "A removed comment can be appealed for 30 days after its removal.",
        )
    row.appeal_text = request.text
    row.appeal_status = "open"
    row.appealed_at = datetime.now(UTC)
    await ctx.session.flush()
    found = _appeal(row)
    assert found is not None
    return found
