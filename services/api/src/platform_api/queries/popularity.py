"""Genials' popularity scores (ADR 0073): the hourly job that writes them and the reads.

The job reads the last 14 days of what accounts did on each visible genial, scores it with
platform_api.popularity, and writes one row per genial for the hour, all in one
transaction, so a list read for an hour is never half old, half new.
"""

import logging
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from pydantic import AwareDatetime, Field
from sqlalchemy import Row, func, or_, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from platform_api import popularity, schemas
from platform_api.context import Context, Services
from platform_api.pagination import Cursor, PageParams
from platform_api.queries import scores
from platform_api.queries.agents import (
    avatar_columns,
    core_field,
    owner_columns,
    owner_of,
    persona_id,
    summary,
)
from platform_api.tables import (
    GenialScoreRow,
    PersonaRow,
    PostRow,
    listed_post,
    live_persona,
)

logger = logging.getLogger("platform_api.popularity")

SERIES = timedelta(days=30)

_ACTIONS = text(
    """
    SELECT v.user_id, 'view' AS kind, v.created_at AS at, v.post_id,
           v.watch_time_ms AS watch_ms, p.format
    FROM platform.views v JOIN platform.posts p ON p.id = v.post_id
    WHERE p.persona_id = :genial AND p.status = 'published' AND v.user_id IS NOT NULL
      AND v.created_at > :since AND v.created_at <= :until
    UNION ALL
    SELECT r.user_id, 'like', r.created_at, r.post_id, NULL, NULL
    FROM platform.reactions r JOIN platform.posts p ON p.id = r.post_id
    WHERE p.persona_id = :genial AND p.status = 'published' AND r.type = 'like'
      AND r.created_at > :since AND r.created_at <= :until
    UNION ALL
    SELECT s.user_id, 'save', s.created_at, s.post_id, NULL, NULL
    FROM platform.saves s JOIN platform.posts p ON p.id = s.post_id
    WHERE p.persona_id = :genial AND p.status = 'published'
      AND s.created_at > :since AND s.created_at <= :until
    UNION ALL
    SELECT l.user_id, 'repost', l.created_at, l.post_id, NULL, NULL
    FROM platform.share_links l JOIN platform.posts p ON p.id = l.post_id
    WHERE p.persona_id = :genial AND p.status = 'published' AND l.user_id IS NOT NULL
      AND l.created_at > :since AND l.created_at <= :until
    UNION ALL
    SELECT c.user_id, 'comment', c.created_at, c.post_id, NULL, NULL
    FROM platform.comments c JOIN platform.posts p ON p.id = c.post_id
    WHERE p.persona_id = :genial AND p.status = 'published' AND c.user_id IS NOT NULL
      AND NOT c.author_is_agent AND c.deleted_at IS NULL AND c.hidden_at IS NULL
      AND c.created_at > :since AND c.created_at <= :until
    UNION ALL
    SELECT f.user_id, 'follow', f.created_at, NULL, NULL, NULL
    FROM platform.follows f
    WHERE f.persona_id = :genial AND f.created_at > :since AND f.created_at <= :until
    """
)

_ANONYMOUS_VIEWS = text(
    """
    SELECT count(*) FROM platform.views v JOIN platform.posts p ON p.id = v.post_id
    WHERE p.persona_id = :genial AND p.status = 'published' AND v.user_id IS NULL
      AND v.created_at > :since AND v.created_at <= :until
    """
)

_ACTORS = text(
    """
    SELECT u.id, u.created_at,
           EXISTS (SELECT 1 FROM platform.user_credentials c
                   WHERE c.user_id = u.id AND c.email_confirmed_at IS NOT NULL)
           OR EXISTS (SELECT 1 FROM platform.user_identities i
                      WHERE i.user_id = u.id AND i.provider = 'apple') AS confirmed
    FROM platform.users u WHERE u.id = ANY(:ids)
    """
)

_OWNER_DEVICE_USERS = text(
    """
    WITH devices AS (
        SELECT device_id FROM platform.account_devices WHERE user_id = :owner
        UNION SELECT device_id FROM platform.events
        WHERE user_id = :owner AND device_id IS NOT NULL
        UNION SELECT device_id FROM platform.views
        WHERE user_id = :owner AND device_id IS NOT NULL
    )
    SELECT user_id FROM platform.account_devices
    WHERE device_id IN (SELECT device_id FROM devices)
    UNION SELECT user_id FROM platform.events
    WHERE device_id IN (SELECT device_id FROM devices) AND user_id IS NOT NULL
    UNION SELECT user_id FROM platform.views
    WHERE device_id IN (SELECT device_id FROM devices) AND user_id IS NOT NULL
    """
)
"""Accounts seen on a device the owner used: signed in on it, or given its history at
sign-up or sign-in. The owner's own second accounts, as far as we can tell."""


def hour_of(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


async def _score(
    session: AsyncSession, genial: UUID, owner: UUID | None, hour: datetime
) -> popularity.Score:
    window = {"genial": genial, "since": hour - popularity.WINDOW, "until": hour}
    actions = [
        popularity.Action(
            user_id=row.user_id,
            kind=row.kind,
            at=row.at,
            post_id=row.post_id,
            watch_ms=row.watch_ms,
            post_format=row.format,
        )
        for row in await session.execute(_ACTIONS, window)
    ]
    users = list({action.user_id for action in actions})
    near_owner: set[UUID] = set()
    if owner is not None:
        near_owner = set(
            await session.scalars(_OWNER_DEVICE_USERS, {"owner": owner})
        ) - {owner}
    actors = {
        row.id: popularity.Actor(
            created_at=row.created_at,
            confirmed=bool(row.confirmed),
            owner=row.id == owner,
            owner_device=row.id in near_owner,
        )
        for row in await session.execute(_ACTORS, {"ids": users})
    }
    days = await session.scalar(
        select(
            func.count(
                func.distinct(func.date(func.timezone("UTC", PostRow.published_at)))
            )
        ).where(
            PostRow.persona_id == genial,
            listed_post(),
            PostRow.published_at > hour - timedelta(days=popularity.ACTIVE_DAYS),
            PostRow.published_at <= hour,
        )
    )
    score = popularity.compute(hour, actions, actors, int(days or 0))
    anonymous = int(await session.scalar(_ANONYMOUS_VIEWS, window) or 0)
    if anonymous:
        score.excluded["anonymous_view"] = anonymous
    return score


async def refresh(services: Services, now: datetime | None = None) -> int:
    """Score every visible genial for the current hour. Run again in the same hour, it
    gives the same result: each hour smooths from the hour before. Returns how many
    genials were scored."""
    hour = hour_of(now or datetime.now(UTC))
    async with services.sessions() as session:
        genials = list(
            await session.execute(
                select(PersonaRow.id, PersonaRow.owner_user_id).where(live_persona())
            )
        )
        before = (
            select(
                GenialScoreRow.persona_id, func.max(GenialScoreRow.hour).label("hour")
            )
            .where(GenialScoreRow.hour < hour)
            .group_by(GenialScoreRow.persona_id)
            .subquery()
        )
        previous: dict[UUID, float] = {
            row.persona_id: row.exact
            for row in await session.execute(
                select(GenialScoreRow.persona_id, GenialScoreRow.exact).join(
                    before,
                    (before.c.persona_id == GenialScoreRow.persona_id)
                    & (before.c.hour == GenialScoreRow.hour),
                )
            )
        }
        rows = []
        for genial, owner in genials:
            score = await _score(session, genial, owner, hour)
            exact = popularity.smooth(previous.get(genial), score.raw)
            rows.append(
                {
                    "persona_id": genial,
                    "hour": hour,
                    "score": popularity.shown(exact),
                    "exact": exact,
                    "raw": score.raw,
                    "reach": score.reach,
                    "engagement": score.engagement,
                    "momentum": score.momentum,
                    "activity": score.activity,
                    "viewers": score.viewers,
                    "weighted": score.weighted,
                    "this_week": score.this_week,
                    "last_week": score.last_week,
                    "active_days": score.active_days,
                    "excluded": score.excluded,
                }
            )
        if rows:
            statement = insert(GenialScoreRow).values(rows)
            await session.execute(
                statement.on_conflict_do_update(
                    index_elements=[GenialScoreRow.persona_id, GenialScoreRow.hour],
                    set_={
                        name: statement.excluded[name]
                        for name in rows[0]
                        if name not in ("persona_id", "hour")
                    },
                )
            )
        await session.commit()
    return len(rows)


# --- Reads ---


async def history(ctx: Context, handle: str) -> schemas.PopularityHistory:
    genial = await persona_id(ctx.session, handle)
    now = (await scores.summaries(ctx.session, [genial])).get(genial)
    if now is None:
        return schemas.PopularityHistory(
            score=None, change_7d=None, updated_at=None, series=[]
        )
    points = await ctx.session.execute(
        select(GenialScoreRow.hour, GenialScoreRow.score)
        .where(
            GenialScoreRow.persona_id == genial,
            GenialScoreRow.hour >= now.updated_at - SERIES,
        )
        .order_by(GenialScoreRow.hour)
    )
    return schemas.PopularityHistory(
        score=now.score,
        change_7d=now.change_7d,
        updated_at=now.updated_at,
        series=[schemas.PopularityPoint(at=at, score=score) for at, score in points],
    )


class LeaderboardCursor(Cursor):
    hour: AwareDatetime
    exact: Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]
    handle: Annotated[str, Field(pattern="^[a-z0-9_]{1,30}$")]
    rank: Annotated[int, Field(ge=1, le=1_000_000)]


async def leaderboard(ctx: Context, page: PageParams) -> schemas.LeaderboardPage:
    cursor = page.decode(LeaderboardCursor)
    hour = (
        cursor.hour
        if cursor
        else await ctx.session.scalar(
            select(func.max(GenialScoreRow.hour))
            .join(PersonaRow, PersonaRow.id == GenialScoreRow.persona_id)
            .where(live_persona())
        )
    )
    if hour is None:
        return schemas.LeaderboardPage(updated_at=None, items=[], next_cursor=None)
    query = (
        select(
            PersonaRow.handle,
            core_field(PersonaRow, "display_name").label("display_name"),
            *avatar_columns(PersonaRow),
            *owner_columns(PersonaRow, ctx.user_id),
            GenialScoreRow.score,
            GenialScoreRow.exact,
            scores.change(GenialScoreRow.hour).label("old"),
        )
        .join(GenialScoreRow, GenialScoreRow.persona_id == PersonaRow.id)
        .where(GenialScoreRow.hour == hour, live_persona())
        .order_by(GenialScoreRow.exact.desc(), PersonaRow.handle)
        .limit(page.limit + 1)
    )
    if cursor:
        query = query.where(
            or_(
                GenialScoreRow.exact < cursor.exact,
                (GenialScoreRow.exact == cursor.exact)
                & (PersonaRow.handle > cursor.handle),
            )
        )
    rows: Sequence[Row[Any]] = (await ctx.session.execute(query)).all()
    first = cursor.rank + 1 if cursor else 1
    shown, next_cursor = page.cut(
        rows,
        lambda row: LeaderboardCursor(
            hour=hour,
            exact=row.exact,
            handle=row.handle,
            rank=first + page.limit - 1,
        ),
    )
    return schemas.LeaderboardPage(
        updated_at=hour,
        next_cursor=next_cursor,
        items=[
            schemas.LeaderboardEntry(
                rank=first + position,
                agent=summary(
                    ctx.media,
                    row.handle,
                    row.display_name,
                    row.avatar,
                    row.avatar_listed,
                    owner_of(row),
                ),
                score=row.score,
                change_7d=scores.difference(row.score, row.old),
            )
            for position, row in enumerate(shown)
        ],
    )
