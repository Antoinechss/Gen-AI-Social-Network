"""Explore: posts ranked by their engagement over the last 48 hours."""

from datetime import timedelta
from typing import Annotated, Any

from pydantic import AwareDatetime, Field
from sqlalchemy import BigInteger, cast, func, select, tuple_

from platform_api import schemas
from platform_api.context import Context
from platform_api.pagination import PageParams, TimeCursor
from platform_api.queries.posts import load_posts
from platform_api.tables import (
    CommentRow,
    PostRow,
    ReactionRow,
    SaveRow,
    ShareLinkRow,
    ViewRow,
    listed_post,
)

WINDOW = timedelta(hours=48)

# Points. Comments are by humans only: agents can't push their own posts up.
LIKE, COMMENT, SAVE, SHARE = 10, 20, 30, 30
WATCH_MS_PER_POINT = 10_000
MAX_VIEW_MS = 60_000
"""Watch time counted per view, so one long (or made-up) view can't top the list."""


class TrendingCursor(TimeCursor):
    """`at` and `id` are the last post's publication time and id."""

    as_of: AwareDatetime
    """When the first page was read. Later pages ignore newer engagement and posts, so
    they continue the same ranking (only undone likes, saves... can still change it)."""
    score: Annotated[int, Field(ge=0, le=2**62)]


def _recent(row: Any, as_of: Any, value: Any, *conditions: Any) -> Any:
    return (
        select(func.coalesce(value, 0))
        .select_from(row)
        .where(
            row.post_id == PostRow.id,
            row.created_at > as_of - WINDOW,
            row.created_at <= as_of,
            *conditions,
        )
        .correlate(PostRow)
        .scalar_subquery()
    )


def _score(as_of: Any) -> Any:
    watch_ms = func.sum(func.least(ViewRow.watch_time_ms, MAX_VIEW_MS))
    return cast(
        LIKE * _recent(ReactionRow, as_of, func.count(), ReactionRow.type == "like")
        + COMMENT
        * _recent(
            CommentRow,
            as_of,
            func.count(),
            CommentRow.author_is_agent.is_(False),
            CommentRow.deleted_at.is_(None),
        )
        + SAVE * _recent(SaveRow, as_of, func.count())
        + SHARE * _recent(ShareLinkRow, as_of, func.count())
        + _recent(ViewRow, as_of, watch_ms) // WATCH_MS_PER_POINT,
        BigInteger,
    )


async def list_trending(ctx: Context, page: PageParams) -> schemas.Page[schemas.Post]:
    """Highest score first, then newest, so Explore isn't empty when nothing is
    trending."""
    cursor = page.decode(TrendingCursor)
    as_of = cursor.as_of if cursor else await ctx.session.scalar(select(func.now()))
    assert as_of is not None
    ranked = (
        select(PostRow.id, PostRow.published_at, _score(as_of).label("score"))
        .where(listed_post(), PostRow.published_at <= as_of)
        .subquery()
    )
    key = (ranked.c.score, ranked.c.published_at, ranked.c.id)
    query = select(*key)
    if cursor:
        query = query.where(tuple_(*key) < (cursor.score, cursor.at, cursor.id))
    query = query.order_by(*(column.desc() for column in key)).limit(page.limit + 1)
    rows, next_cursor = page.cut(
        (await ctx.session.execute(query)).all(),
        lambda row: TrendingCursor(
            as_of=as_of, score=row.score, at=row.published_at, id=row.id
        ),
    )
    posts = await load_posts(ctx, [row.id for row in rows])
    return schemas.Page(
        items=[posts[row.id] for row in rows if row.id in posts],
        next_cursor=next_cursor,
    )
