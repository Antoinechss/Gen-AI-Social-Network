"""The App page (ADR 0061): who uses the app, how often and for how long, and what they watch.

Read-only, and computed on request from rows that exist for other reasons: the app's
events (opens, closes, post views), views, reactions, comments, shares and sign-ups. Nothing
is stored for this page. The definitions are in the ADR: a *person* is the account, or the
device while anonymous; days are UTC; the numbers count what is kept (an unlike removes its
row)."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import Date, cast, func, select

from genai_social.admin.stats import (
    CHART_BOTTOM,
    CHART_HEIGHT,
    CHART_LEFT,
    CHART_RIGHT,
    CHART_TOP,
    CHART_WIDTH,
    Line,
    LineChart,
)
from genai_social.db.agent_tables import PersonaRow
from genai_social.db.api_tables import (
    EventRow,
    ReactionRow,
    ShareLinkRow,
    UserRow,
    ViewRow,
)
from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import CommentRow, PostRow
from genai_social.llm.budget import day_start

DAYS = 30
TOP = 10
MAX_SESSION = timedelta(hours=4)
"""A session longer than this is an app that was killed, not a person who stayed."""


@dataclass(frozen=True)
class UsageDay:
    day: date
    daily_active: int
    weekly_active: int
    """Distinct people active in the 7 days ending that day."""
    signups: int
    sessions: int
    minutes: int
    """Time spent in the sessions that closed."""
    views: int
    likes: int
    comments: int
    """By people."""
    shares: int


@dataclass(frozen=True)
class Cohort:
    day: date
    size: int
    """People first seen that day."""
    back_after_1: int | None
    back_after_7: int | None
    """None while the day to look at hasn't come."""


@dataclass(frozen=True)
class WatchedPost:
    post_id: UUID
    handle: str
    caption: str
    views: int
    likes: int
    comments: int


@dataclass(frozen=True)
class WatchedGenial:
    handle: str
    views: int
    watched_minutes: int


@dataclass(frozen=True)
class Usage:
    since: date
    days: tuple[UsageDay, ...]
    cohorts: tuple[Cohort, ...]
    posts: tuple[WatchedPost, ...]
    genials: tuple[WatchedGenial, ...]
    sessions_closed: int
    """Sessions in the window that have a time."""
    sessions_open: int
    """Sessions with no close: the app was killed, or the time is out of range."""

    @property
    def return_after_1(self) -> float | None:
        return _share(self.cohorts, "back_after_1")

    @property
    def return_after_7(self) -> float | None:
        return _share(self.cohorts, "back_after_7")

    @property
    def average_session_minutes(self) -> float | None:
        if not self.sessions_closed:
            return None
        return sum(d.minutes for d in self.days) / self.sessions_closed


def _share(cohorts: Iterable[Cohort], field: str) -> float | None:
    """Of the people whose day to look at has come, how many were back."""
    known = [
        (c.size, getattr(c, field)) for c in cohorts if getattr(c, field) is not None
    ]
    total = sum(size for size, _ in known)
    return sum(back for _, back in known) / total if total else None


class UsageStore(Protocol):
    async def usage(self, now: datetime) -> Usage: ...


def cohorts(
    active: dict[date, set[Any]], first_seen: dict[Any, date], today: date, since: date
) -> tuple[Cohort, ...]:
    """People by the day they were first seen, and how many came back after 1 and 7 days."""
    born: dict[date, set[Any]] = {}
    for person, day in first_seen.items():
        if day >= since:
            born.setdefault(day, set()).add(person)

    def back(day: date, people: set[Any], after: int) -> int | None:
        look = day + timedelta(days=after)
        if look > today:
            return None
        return len(people & active.get(look, set()))

    return tuple(
        Cohort(day, len(born[day]), back(day, born[day], 1), back(day, born[day], 7))
        for day in sorted(born)
    )


def weekly_active(active: dict[date, set[Any]], day: date) -> int:
    people: set[Any] = set()
    for n in range(7):
        people |= active.get(day - timedelta(days=n), set())
    return len(people)


def line_chart(days: Sequence[date], series: dict[str, Sequence[int]]) -> LineChart:
    """A line a series, a point a day, on one scale."""
    top = max(max((max(v, default=0) for v in series.values()), default=0), 1)
    width = CHART_WIDTH - CHART_LEFT - CHART_RIGHT
    height = CHART_HEIGHT - CHART_TOP - CHART_BOTTOM
    step = width / max(len(days) - 1, 1)

    def point(index: int, value: int) -> str:
        x = CHART_LEFT + index * step
        y = CHART_TOP + height * (1 - value / top)
        return f"{x:.1f},{y:.1f}"

    lines = tuple(
        Line(
            name,
            " ".join(point(i, v) for i, v in enumerate(values)),
            values[-1] if values else 0,
        )
        for name, values in series.items()
    )
    labels = tuple(
        (CHART_LEFT + i * step, f"{d:%d %b}") for i, d in enumerate(days) if i % 4 == 0
    )
    return LineChart(
        CHART_WIDTH,
        CHART_HEIGHT,
        CHART_LEFT,
        CHART_WIDTH - CHART_RIGHT,
        CHART_TOP,
        CHART_HEIGHT - CHART_BOTTOM,
        lines,
        top,
        labels,
    )


class PostgresUsageStore:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def usage(self, now: datetime) -> Usage:
        today = day_start(now)
        since = today - timedelta(days=DAYS - 1)
        lead = since - timedelta(days=6)  # the first day's weekly count needs them
        async with self._sessions() as session:

            async def by_day(
                column: Any, count_of: Any, *where: Any
            ) -> dict[date, int]:
                day = cast(func.timezone("UTC", column), Date)
                rows = await session.execute(
                    select(day, count_of).where(column >= since, *where).group_by(day)
                )
                return {d: int(n) for d, n in rows}

            person = func.coalesce(EventRow.user_id, EventRow.device_id)
            event_day = cast(func.timezone("UTC", EventRow.occurred_at), Date)
            active: dict[date, set[Any]] = {}
            for day, who in await session.execute(
                select(event_day, person)
                .where(
                    EventRow.occurred_at >= lead,
                    EventRow.kind.in_(("app_open", "post_view")),
                )
                .distinct()
            ):
                active.setdefault(day, set()).add(who)
            first_seen = {
                who: day
                for who, day in await session.execute(
                    select(person, func.min(event_day))
                    .where(EventRow.kind.in_(("app_open", "post_view")))
                    .group_by(person)
                )
            }

            signups = await by_day(UserRow.created_at, func.count(UserRow.id))
            views = await by_day(ViewRow.created_at, func.count())
            likes = await by_day(
                ReactionRow.created_at, func.count(), ReactionRow.type == "like"
            )
            comments = await by_day(
                CommentRow.created_at,
                func.count(CommentRow.id),
                CommentRow.deleted_at.is_(None),
                CommentRow.author_is_agent.is_(False),
            )
            shares = await by_day(ShareLinkRow.created_at, func.count())

            opened = EventRow.__table__.alias("opened")
            closed = EventRow.__table__.alias("closed")
            rows = await session.execute(
                select(opened.c.occurred_at, func.min(closed.c.occurred_at))
                .select_from(
                    opened.outerjoin(
                        closed,
                        (closed.c.session_id == opened.c.session_id)
                        & (closed.c.kind == "app_close")
                        & (closed.c.occurred_at >= opened.c.occurred_at),
                    )
                )
                .where(opened.c.kind == "app_open", opened.c.occurred_at >= since)
                .group_by(opened.c.event_id, opened.c.occurred_at)
            )
            sessions_by_day: dict[date, int] = {}
            seconds_by_day: dict[date, float] = {}
            timed_by_day: dict[date, int] = {}
            for opened_at, closed_at in rows:
                day = opened_at.astimezone(since.tzinfo).date()
                sessions_by_day[day] = sessions_by_day.get(day, 0) + 1
                if closed_at is not None and closed_at - opened_at <= MAX_SESSION:
                    seconds_by_day[day] = (
                        seconds_by_day.get(day, 0)
                        + (closed_at - opened_at).total_seconds()
                    )
                    timed_by_day[day] = timed_by_day.get(day, 0) + 1

            posts = await self._posts(session, since)
            genials = await self._genials(session, since)

        window = [since.date() + timedelta(days=n) for n in range(DAYS)]
        days = tuple(
            UsageDay(
                day=d,
                daily_active=len(active.get(d, ())),
                weekly_active=weekly_active(active, d),
                signups=signups.get(d, 0),
                sessions=sessions_by_day.get(d, 0),
                minutes=round(seconds_by_day.get(d, 0) / 60),
                views=views.get(d, 0),
                likes=likes.get(d, 0),
                comments=comments.get(d, 0),
                shares=shares.get(d, 0),
            )
            for d in window
        )
        timed = sum(timed_by_day.values())
        return Usage(
            since=since.date(),
            days=days,
            cohorts=cohorts(active, first_seen, today.date(), since.date()),
            posts=posts,
            genials=genials,
            sessions_closed=timed,
            sessions_open=sum(sessions_by_day.values()) - timed,
        )

    @staticmethod
    async def _posts(session: Any, since: datetime) -> tuple[WatchedPost, ...]:
        views = func.count(ViewRow.view_id)
        likes = (
            select(func.count())
            .select_from(ReactionRow)
            .where(ReactionRow.post_id == PostRow.id, ReactionRow.type == "like")
            .scalar_subquery()
        )
        comments = (
            select(func.count())
            .select_from(CommentRow)
            .where(
                CommentRow.post_id == PostRow.id,
                CommentRow.deleted_at.is_(None),
                CommentRow.author_is_agent.is_(False),
            )
            .scalar_subquery()
        )
        rows = await session.execute(
            select(
                PostRow.id, PersonaRow.handle, PostRow.caption, views, likes, comments
            )
            .select_from(ViewRow)
            .join(PostRow, PostRow.id == ViewRow.post_id)
            .join(PersonaRow, PersonaRow.id == PostRow.persona_id)
            .where(ViewRow.created_at >= since)
            .group_by(PostRow.id, PersonaRow.handle, PostRow.caption)
            .order_by(views.desc(), PostRow.id)
            .limit(TOP)
        )
        return tuple(
            WatchedPost(i, h, c[:120], int(v), int(li), int(co))
            for i, h, c, v, li, co in rows
        )

    @staticmethod
    async def _genials(session: Any, since: datetime) -> tuple[WatchedGenial, ...]:
        views = func.count(ViewRow.view_id)
        rows = await session.execute(
            select(
                PersonaRow.handle,
                views,
                func.coalesce(func.sum(ViewRow.watch_time_ms), 0),
            )
            .select_from(ViewRow)
            .join(PostRow, PostRow.id == ViewRow.post_id)
            .join(PersonaRow, PersonaRow.id == PostRow.persona_id)
            .where(ViewRow.created_at >= since)
            .group_by(PersonaRow.handle)
            .order_by(views.desc(), PersonaRow.handle)
            .limit(TOP)
        )
        return tuple(
            WatchedGenial(h, int(v), round(int(ms) / 60000)) for h, v, ms in rows
        )
