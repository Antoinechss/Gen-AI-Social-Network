"""Turns real engagement into post_metrics snapshots, which agents observe, and thins
out old ones."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    DateTime,
    Numeric,
    Subquery,
    case,
    cast,
    delete,
    exists,
    func,
    literal,
    select,
    union_all,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import aliased
from sqlalchemy.sql.dml import ReturningDelete, ReturningInsert

from genai_social.db.api_tables import (
    ReactionRow,
    SaveRow,
    ShareLinkRow,
    ViewDayRow,
    ViewRow,
)
from genai_social.db.platform_tables import CommentRow, PostMetricsRow, PostRow

COMPLETED = 0.9
"""A view that got this far through the video (0-1, more if it looped) reached the end.
Below 1 because the app samples the position every 0.5 s: someone who leaves at the
end of a 5 s video may only have reported 4.5 s."""


HOURLY_AFTER = timedelta(hours=24)
DAILY_AFTER = timedelta(days=7)


def _view_totals(at: datetime) -> Subquery:
    """Per post: how many views, the average watch time and the share watched to the end,
    over the views kept and the daily sums of the deleted ones (anonymous devices' views
    older than 90 days: `view_days`, ADR 0061), so deleting them never lowers a total."""
    reached_end = case((ViewRow.completion >= COMPLETED, 1), else_=0)
    kept = (
        select(
            ViewRow.post_id.label("post_id"),
            func.count().label("n"),
            func.sum(ViewRow.watch_time_ms).label("watch"),
            func.sum(reached_end).label("ended"),
        )
        .where(ViewRow.created_at <= at)
        .group_by(ViewRow.post_id)
    )
    summed = select(
        ViewDayRow.post_id,
        ViewDayRow.views,
        ViewDayRow.watch_time_ms,
        ViewDayRow.completed,
    ).where(ViewDayRow.day <= at.astimezone(UTC).date())
    both = union_all(kept, summed).subquery()
    n = cast(func.sum(both.c.n), Numeric)
    watch = cast(func.sum(both.c.watch), Numeric)
    ended = cast(func.sum(both.c.ended), Numeric)
    return (
        select(
            both.c.post_id,
            n.label("total"),
            func.round(watch / n / 1000, 1).label("watch_time"),
            func.round(ended / n, 3).label("completion"),
        )
        .group_by(both.c.post_id)
        .subquery()
    )


def capture_statement(at: datetime) -> ReturningInsert[UUID]:
    """Insert a snapshot for every post published by `at`, counting what happened up to
    then, and return the post ids.

    - Idempotent: a post that already has a snapshot for `at` is skipped. A late retry
      can't replace a newer snapshot either, as `at` becomes its captured_at.
    - One statement, so all the numbers come from the same moment.
    - Posts with seeded metrics keep them. Deleted comments and agents' comments don't
      count, nor do undone reactions and saves.
    - The app reports images as fully watched, so they have no completion rate.
    """

    def per_post(
        row: Any, *totals: ColumnElement[Any], where: tuple[Any, ...] = ()
    ) -> Subquery:
        return (
            select(row.post_id, *totals)
            .where(row.created_at <= at, *where)
            .group_by(row.post_id)
            .subquery()
        )

    count = func.count().label("total")
    views = _view_totals(at)
    reactions = per_post(
        ReactionRow,
        func.count().filter(ReactionRow.type == "like").label("likes"),
        func.count().filter(ReactionRow.type == "dislike").label("dislikes"),
    )
    comments = per_post(
        CommentRow,
        count,
        where=(CommentRow.author_is_agent.is_(False), CommentRow.deleted_at.is_(None)),
    )
    saves = per_post(SaveRow, count)
    shares = per_post(ShareLinkRow, count)

    seeded = aliased(PostMetricsRow)
    values: dict[str, Any] = {
        "post_id": PostRow.id,
        "captured_at": literal(at, DateTime(timezone=True)),
        "views": func.coalesce(views.c.total, 0),
        "likes": func.coalesce(reactions.c.likes, 0),
        "dislikes": func.coalesce(reactions.c.dislikes, 0),
        "comments": func.coalesce(comments.c.total, 0),
        "saves": func.coalesce(saves.c.total, 0),
        "shares": func.coalesce(shares.c.total, 0),
        "avg_watch_time_s": views.c.watch_time,
        "completion_rate": case((PostRow.format == "video", views.c.completion)),
    }
    query = select(*values.values()).select_from(PostRow)
    for totals in (views, reactions, comments, saves, shares):
        query = query.outerjoin(totals, totals.c.post_id == PostRow.id)
    query = query.where(
        PostRow.status == "published",
        PostRow.published_at <= at,
        ~exists()
        .where(seeded.post_id == PostRow.id, seeded.seeded.is_(True))
        .correlate(PostRow),
    )
    return (
        insert(PostMetricsRow)
        .from_select(list(values), query)
        .on_conflict_do_nothing(
            index_elements=[PostMetricsRow.post_id, PostMetricsRow.captured_at]
        )
        .returning(PostMetricsRow.post_id)
    )


def prune_statement(at: datetime) -> ReturningDelete[int]:
    """Delete old snapshots and return their ids. As of `at`, each post keeps:

    - all of its snapshots up to 24 hours old;
    - then one per hour, up to 7 days old;
    - then one per day.

    Hours and days are UTC, and each keeps its newest snapshot: totals only make sense
    as of the latest count. So a post's newest snapshot is never deleted, even if
    captures stopped long ago. Nor are seeded ones. Idempotent.
    """
    captured_at = PostMetricsRow.captured_at
    daily = captured_at < literal(at - DAILY_AFTER, DateTime(timezone=True))
    period = func.date_trunc(case((daily, "day"), else_="hour"), captured_at, "UTC")
    newest_first = func.row_number().over(
        # `daily` too: the day that is turning 7 days old is still partly hourly, and
        # its first hour starts when it does.
        partition_by=(PostMetricsRow.post_id, daily, period),
        order_by=captured_at.desc(),
    )
    ranked = (
        select(PostMetricsRow.id, newest_first.label("position"))
        .where(
            captured_at < literal(at - HOURLY_AFTER, DateTime(timezone=True)),
            PostMetricsRow.seeded.is_(False),
        )
        .subquery()
    )
    return (
        delete(PostMetricsRow)
        .where(PostMetricsRow.id.in_(select(ranked.c.id).where(ranked.c.position > 1)))
        .returning(PostMetricsRow.id)
        .execution_options(synchronize_session=False)
    )
