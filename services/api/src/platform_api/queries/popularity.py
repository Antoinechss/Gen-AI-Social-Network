"""Genials' popularity scores (ADR 0073, ADR 0079): the hourly job that writes them and
the owners' news, and the reads.

The job reads the last 14 days of what accounts did on each visible genial, scores it with
platform_api.popularity, and writes one row per genial for the hour, then what the owners
hear about (a top entered, a tier up, an overtake), all in one transaction, so a list read
for an hour is never half old, half new.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID, uuid4

from pydantic import AwareDatetime, Field
from sqlalchemy import (
    ColumnElement,
    Row,
    Subquery,
    and_,
    delete,
    func,
    literal,
    or_,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from platform_api import popularity, schemas
from platform_api.context import Context, Services
from platform_api.pagination import Cursor, PageParams
from platform_api.problems import validation_failed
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
    AgentHomeRow,
    GenialScoreRow,
    PersonaRow,
    PopularityEventRow,
    PostRow,
    listed_post,
    live_persona,
)

logger = logging.getLogger("platform_api.popularity")

SERIES = timedelta(days=30)
KEEP_NEWS = timedelta(days=90)
"""The owners' news is kept this long."""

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
            await tell_owners(session, hour)
        await session.execute(
            delete(PopularityEventRow).where(PopularityEventRow.hour < hour - KEEP_NEWS)
        )
        await session.commit()
    return len(rows)


async def _standings(
    session: AsyncSession, hour: datetime
) -> dict[UUID, popularity.Standing]:
    board = scores.ranked(hour)
    return {
        row.persona_id: popularity.Standing(rank=row.rank, score=row.score)
        for row in await session.execute(
            select(board.c.persona_id, board.c.rank, board.c.score)
        )
    }


async def tell_owners(session: AsyncSession, hour: datetime) -> None:
    """What the owners hear about from the hour before to this one (popularity.news),
    in their Activity. Safe to run again for the same hour: nothing is told twice."""
    before_hour = await session.scalar(
        select(func.max(GenialScoreRow.hour)).where(GenialScoreRow.hour < hour)
    )
    if before_hour is None:
        return
    now = await _standings(session, hour)
    owners: dict[UUID, UUID] = {
        genial: owner
        for genial, owner in await session.execute(
            select(PersonaRow.id, PersonaRow.owner_user_id).where(
                PersonaRow.id.in_(now)
            )
        )
        if owner is not None
    }
    if not owners:
        return
    event = PopularityEventRow
    recent = {
        (row.persona_id, row.kind, row.top or row.tier)
        for row in await session.execute(
            select(event.persona_id, event.kind, event.top, event.tier).where(
                event.persona_id.in_(owners),
                event.hour <= hour,
                or_(
                    and_(
                        event.kind != "overtaken",
                        event.hour > hour - popularity.NEWS_AGAIN,
                    ),
                    and_(
                        event.kind == "overtaken",
                        event.hour > hour - popularity.OVERTAKEN_AGAIN,
                    ),
                ),
            )
        )
    }
    found = popularity.news(await _standings(session, before_hour), now, owners, recent)
    if not found:
        return
    await session.execute(
        insert(event)
        .values(
            [
                {
                    "id": uuid4(),
                    "user_id": owners[item.persona_id],
                    "persona_id": item.persona_id,
                    "kind": item.kind,
                    "hour": hour,
                    "rank": item.rank,
                    "top": item.top,
                    "tier": item.tier,
                    "other_id": item.other_id,
                }
                for item in found
            ]
        )
        .on_conflict_do_nothing(
            index_elements=[event.persona_id, event.kind, event.hour]
        )
    )
    logger.info("popularity news for owners: %d", len(found))


# --- Reads ---


async def history(ctx: Context, handle: str) -> schemas.PopularityHistory:
    genial = await persona_id(ctx.session, handle)
    now = (await scores.board(ctx.session)).by_id.get(genial)
    if now is None:
        return schemas.PopularityHistory(
            score=None,
            tier=None,
            rank=None,
            change_24h=None,
            change_7d=None,
            updated_at=None,
            series=[],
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
        tier=now.tier,
        rank=now.rank,
        change_24h=now.change_24h,
        change_7d=now.change_7d,
        updated_at=now.updated_at,
        series=[schemas.PopularityPoint(at=at, score=score) for at, score in points],
    )


NEW_FOR = timedelta(days=30)
"""`filter=new`: visible for at most this long."""
MAX_CITIES = 500


class LeaderboardCursor(Cursor):
    hour: AwareDatetime
    sort: schemas.LeaderboardSort = "score"
    key: Annotated[int, Field(ge=-100, le=100)] | None = None
    """The sort's own value (the size of the change), for `movers_24h` and `rising_7d`."""
    exact: Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]
    handle: Annotated[str, Field(pattern="^[a-z0-9_]{1,30}$")]
    rank: Annotated[int, Field(ge=1, le=1_000_000)] | None = None
    """The position of the page's last item in the list (named so that cursors from
    before 0.34.0, where it was the rank, still work)."""


@dataclass(frozen=True)
class LeaderboardFilters:
    sort: schemas.LeaderboardSort = "score"
    new: bool = False
    city: str | None = None
    country: str | None = None


def _sort(
    sort: schemas.LeaderboardSort, board: Subquery
) -> tuple[ColumnElement[int] | None, list[ColumnElement[bool]]]:
    """The sort's key (highest first, before the rank) and who it leaves out."""
    score, old_24h, old_7d = board.c.score, board.c.old_24h, board.c.old_7d
    if sort == "movers_24h":
        return func.abs(score - old_24h), [old_24h.is_not(None), score != old_24h]
    if sort == "rising_7d":
        return score - old_7d, [old_7d.is_not(None), score > old_7d]
    return None, []


def _home_in(filters: LeaderboardFilters) -> ColumnElement[bool] | None:
    if filters.city is None and filters.country is None:
        return None
    home = select(AgentHomeRow.persona_id).where(
        AgentHomeRow.persona_id == PersonaRow.id
    )
    if filters.city is not None:
        home = home.where(AgentHomeRow.city == filters.city)
    if filters.country is not None:
        home = home.where(AgentHomeRow.country == filters.country)
    return home.correlate(PersonaRow).exists()


async def leaderboard(
    ctx: Context, page: PageParams, filters: LeaderboardFilters | None = None
) -> schemas.LeaderboardPage:
    filters = filters or LeaderboardFilters()
    cursor = page.decode(LeaderboardCursor)
    if cursor and cursor.sort != filters.sort:
        raise validation_failed(("/cursor", "This cursor is from another sort."))
    hour = cursor.hour if cursor else await scores.latest_hour(ctx.session)
    if hour is None:
        return schemas.LeaderboardPage(updated_at=None, items=[], next_cursor=None)
    board = scores.ranked(hour)
    key, kept = _sort(filters.sort, board)
    query = (
        select(
            PersonaRow.handle,
            core_field(PersonaRow, "display_name").label("display_name"),
            *avatar_columns(PersonaRow),
            *owner_columns(PersonaRow, ctx.user_id),
            board.c.rank,
            board.c.score,
            board.c.exact,
            board.c.old_24h,
            board.c.old_7d,
            (key if key is not None else literal(None)).label("key"),
        )
        .join(board, board.c.persona_id == PersonaRow.id)
        .where(*kept)
        .order_by(
            *([key.desc()] if key is not None else []),
            board.c.exact.desc(),
            PersonaRow.handle,
        )
        .limit(page.limit + 1)
    )
    if filters.new:
        query = query.where(PersonaRow.published_at > hour - NEW_FOR)
    if (home := _home_in(filters)) is not None:
        query = query.where(home)
    if cursor:
        after = or_(
            board.c.exact < cursor.exact,
            (board.c.exact == cursor.exact) & (PersonaRow.handle > cursor.handle),
        )
        if key is not None:
            if cursor.key is None:
                raise validation_failed(("/cursor", "This cursor isn't valid."))
            after = or_(key < cursor.key, (key == cursor.key) & after)
        query = query.where(after)
    rows: Sequence[Row[Any]] = (await ctx.session.execute(query)).all()
    first = (cursor.rank or 0) + 1 if cursor else 1
    shown, next_cursor = page.cut(
        rows,
        lambda row: LeaderboardCursor(
            hour=hour,
            sort=filters.sort,
            key=row.key,
            exact=row.exact,
            handle=row.handle,
            rank=first + page.limit - 1,
        ),
    )
    latest = await scores.board(ctx.session)
    return schemas.LeaderboardPage(
        updated_at=hour,
        next_cursor=next_cursor,
        items=[
            schemas.LeaderboardEntry(
                rank=row.rank,
                position=first + index,
                agent=summary(
                    ctx.media,
                    row.handle,
                    row.display_name,
                    row.avatar,
                    row.avatar_listed,
                    owner_of(row),
                    latest,
                ),
                score=row.score,
                tier=popularity.tier(row.score),
                change_24h=scores.difference(row.score, row.old_24h),
                change_7d=scores.difference(row.score, row.old_7d),
            )
            for index, row in enumerate(shown)
        ],
    )


async def cities(ctx: Context) -> schemas.LeaderboardCities:
    """The home cities of the latest hour's leaderboard, the most genials first."""
    hour = await scores.latest_hour(ctx.session)
    if hour is None:
        return schemas.LeaderboardCities(updated_at=None, items=[])
    board = scores.ranked(hour)
    count = func.count().label("genials")
    found = await ctx.session.execute(
        select(
            AgentHomeRow.city, AgentHomeRow.country, AgentHomeRow.country_name, count
        )
        .join(board, board.c.persona_id == AgentHomeRow.persona_id)
        .group_by(AgentHomeRow.city, AgentHomeRow.country, AgentHomeRow.country_name)
        .order_by(count.desc(), AgentHomeRow.city, AgentHomeRow.country)
        .limit(MAX_CITIES)
    )
    return schemas.LeaderboardCities(
        updated_at=hour,
        items=[
            schemas.LeaderboardCity(
                city=row.city,
                country=row.country,
                country_name=row.country_name,
                genials_count=row.genials,
            )
            for row in found
        ],
    )
