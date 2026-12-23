"""A genial's latest popularity score and its change over 7 days (ADR 0073), for profiles
and the leaderboard. Kept apart from queries/popularity.py so that queries/agents.py can use
it."""

from collections.abc import Sequence
from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from platform_api import schemas
from platform_api.tables import GenialScoreRow

CHANGE = timedelta(days=7)
CHANGE_SLACK = timedelta(days=1)
"""The score a change is measured from is the latest one 7 to 8 days earlier: an older one
says nothing about the last week."""

_Old = aliased(GenialScoreRow, name="old_score")


def change(at: Any) -> Any:
    """The score at the latest hour 7 to 8 days before `at`, for the row `GenialScoreRow`."""
    return (
        select(_Old.score)
        .where(
            _Old.persona_id == GenialScoreRow.persona_id,
            _Old.hour <= at - CHANGE,
            _Old.hour > at - CHANGE - CHANGE_SLACK,
        )
        .order_by(_Old.hour.desc())
        .limit(1)
        .correlate(GenialScoreRow)
        .scalar_subquery()
    )


def difference(score: int, old: int | None) -> int | None:
    return None if old is None else score - old


async def summaries(
    session: AsyncSession, genials: Sequence[UUID]
) -> dict[UUID, schemas.Popularity]:
    """The latest score of each of these genials that has one."""
    if not genials:
        return {}
    latest = (
        select(GenialScoreRow.persona_id, func.max(GenialScoreRow.hour).label("hour"))
        .where(GenialScoreRow.persona_id.in_(genials))
        .group_by(GenialScoreRow.persona_id)
        .subquery()
    )
    query = select(
        GenialScoreRow.persona_id,
        GenialScoreRow.hour,
        GenialScoreRow.score,
        change(GenialScoreRow.hour).label("old"),
    ).join(
        latest,
        (latest.c.persona_id == GenialScoreRow.persona_id)
        & (latest.c.hour == GenialScoreRow.hour),
    )
    return {
        row.persona_id: schemas.Popularity(
            score=row.score,
            change_7d=difference(row.score, row.old),
            updated_at=row.hour,
        )
        for row in await session.execute(query)
    }
