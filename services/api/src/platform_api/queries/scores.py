"""A genial's popularity at the latest hour (ADR 0073, ADR 0079): its score, tier, rank in
the hour's leaderboard and changes over 24 hours and 7 days, the same in every
AgentSummary. Kept apart from queries/popularity.py so that queries/agents.py can use it.

`board` reads the latest hour's whole leaderboard once per request (it is cached on the
request's session): a page of posts asks for it once, however many genials it shows."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import Subquery, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from platform_api import popularity, schemas
from platform_api.tables import GenialScoreRow, PersonaRow, live_persona

type Period = tuple[timedelta, timedelta]

CHANGE_7D: Period = (timedelta(days=7), timedelta(days=1))
"""The score a 7-day change is measured from is the latest one 7 to 8 days earlier: an
older one says nothing about the last week."""
CHANGE_24H: Period = (timedelta(hours=24), timedelta(hours=2))
"""And a 24-hour change, from the latest one 24 to 26 hours earlier (an hour the job
missed still has one)."""

_Old = aliased(GenialScoreRow, name="old_score")
_BOARD = "platform_api.scores.board"


def old_score(at: Any, period: Period) -> Any:
    """The score at the latest hour `period` before `at` (with its slack), for the row
    `GenialScoreRow`."""
    since, slack = period
    return (
        select(_Old.score)
        .where(
            _Old.persona_id == GenialScoreRow.persona_id,
            _Old.hour <= at - since,
            _Old.hour > at - since - slack,
        )
        .order_by(_Old.hour.desc())
        .limit(1)
        .correlate(GenialScoreRow)
        .scalar_subquery()
    )


def difference(score: int, old: int | None) -> int | None:
    return None if old is None else score - old


def ranked(hour: Any) -> Subquery:
    """One hour's leaderboard: every visible genial scored at `hour`, with its `rank` from
    1 (by the exact score, then the handle) and its scores 24 hours (`old_24h`) and 7 days
    (`old_7d`) before."""
    return (
        select(
            GenialScoreRow.persona_id,
            GenialScoreRow.hour,
            GenialScoreRow.score,
            GenialScoreRow.exact,
            PersonaRow.handle,
            func.row_number()
            .over(order_by=(GenialScoreRow.exact.desc(), PersonaRow.handle))
            .label("rank"),
            old_score(GenialScoreRow.hour, CHANGE_24H).label("old_24h"),
            old_score(GenialScoreRow.hour, CHANGE_7D).label("old_7d"),
        )
        .join(PersonaRow, PersonaRow.id == GenialScoreRow.persona_id)
        .where(GenialScoreRow.hour == hour, live_persona())
        .subquery("ranked")
    )


def popularity_of(row: Any) -> schemas.Popularity:
    """From a row of `ranked`."""
    return schemas.Popularity(
        score=row.score,
        tier=popularity.tier(row.score),
        rank=row.rank,
        change_24h=difference(row.score, row.old_24h),
        change_7d=difference(row.score, row.old_7d),
        updated_at=row.hour,
    )


async def latest_hour(session: AsyncSession) -> datetime | None:
    """The hour of the leaderboard now: the latest one a visible genial has a score for."""
    hour: datetime | None = await session.scalar(
        select(func.max(GenialScoreRow.hour))
        .join(PersonaRow, PersonaRow.id == GenialScoreRow.persona_id)
        .where(live_persona())
    )
    return hour


@dataclass(frozen=True)
class Board:
    """The latest hour's popularity of every genial in it."""

    hour: datetime | None
    by_id: Mapping[UUID, schemas.Popularity]
    by_handle: Mapping[str, schemas.Popularity]


async def board(session: AsyncSession) -> Board:
    """The latest hour's leaderboard, read once per request (session)."""
    cached = session.info.get(_BOARD)
    if isinstance(cached, Board):
        return cached
    hour = await latest_hour(session)
    by_id: dict[UUID, schemas.Popularity] = {}
    by_handle: dict[str, schemas.Popularity] = {}
    if hour is not None:
        table = ranked(hour)
        for row in await session.execute(select(table)):
            by_id[row.persona_id] = by_handle[row.handle] = popularity_of(row)
    found = Board(hour, by_id, by_handle)
    session.info[_BOARD] = found
    return found
