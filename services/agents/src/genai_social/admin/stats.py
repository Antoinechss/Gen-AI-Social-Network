"""The Platform stats page (issue #104): activity over the alpha's two weeks, engagement
per agent, and the alpha's pass criteria, each green, red or "not measured".

Read-only. A criterion that nothing records yet is **not measured**: never green, and
never a zero. Targets are the owner's drafts (the alpha test plan), kept in `CRITERIA`
so that changing one is a one line change."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal, Protocol

from sqlalchemy import Date, cast, func, select, union_all

from genai_social.db.agent_tables import CostEventRow, PersonaRow
from genai_social.db.api_tables import (
    CommentLikeRow,
    FollowRow,
    ReactionRow,
    SaveRow,
    ViewRow,
)
from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import CommentRow, PostRow
from genai_social.llm.budget import day_start

DAYS = 14
"""The alpha: two weeks."""

Status = Literal["met", "missed", "not_measured"]

# The alpha's targets (docs of the owner's alpha test plan).
MIN_PUBLISHED_ON_SCHEDULE = Decimal("0.90")
MAX_REJECTED_AT_REVIEW = Decimal("0.20")
MAX_MEDIAN_REPLY_MINUTES = 30
MONTHLY_SPEND_EUR = Decimal(200)


@dataclass(frozen=True)
class DayPoint:
    day: date
    active_people: int
    """Distinct signed-in people who commented, reacted, followed or viewed."""
    human_comments: int
    agent_comments: int


@dataclass(frozen=True)
class AgentStat:
    handle: str
    posts: int
    """Published in the window."""
    likes: int
    comments: int
    """By people, under its posts."""
    views: int


@dataclass(frozen=True)
class Criterion:
    name: str
    target: str
    value: str | None
    """What was measured, as text; None when it wasn't."""
    status: Status
    note: str = ""
    euros: tuple[Decimal, Decimal] | None = None
    """For spending: what was spent and what the pace allows, shown with the euro
    macros (their dollars are in a tooltip)."""


@dataclass(frozen=True)
class Stats:
    since: date
    days: tuple[DayPoint, ...]
    agents: tuple[AgentStat, ...]
    criteria: tuple[Criterion, ...]


class StatsStore(Protocol):
    async def stats(self, now: datetime) -> Stats: ...


def not_measured(name: str, target: str, why: str) -> Criterion:
    return Criterion(name, target, None, "not_measured", why)


def judge(ok: bool) -> Status:
    return "met" if ok else "missed"


def criteria(
    *,
    published: int,
    rejected: int,
    failed_runs_week: int,
    median_reply_minutes: float | None,
    month_spend_eur: Decimal,
    now: datetime,
    monthly_eur: Decimal = MONTHLY_SPEND_EUR,
) -> tuple[Criterion, ...]:
    """The pass criteria. Only what the database can give is measured."""
    out: list[Criterion] = [
        not_measured(
            "Posts published on schedule",
            "90% or more of those planned",
            "Plans aren't recorded: nothing says what was meant to go out.",
        ),
        # Only failed runs that made a paid call leave a record: a run that fails before
        # one (or whose tagging failed, or that was terminated) isn't seen. So a count is
        # proof of a miss, and no count proves nothing.
        Criterion(
            "Post runs that failed",
            "0 a week that need a hand fix",
            f"{failed_runs_week} this week" if failed_runs_week else "none recorded",
            "missed" if failed_runs_week else "not_measured",
            "Last 7 days. Only failed runs that made a paid call are recorded, so this "
            "can't show that nothing failed.",
        ),
        not_measured(
            "Story or topic changes traced to comments",
            "At least 1 per genial per week",
            "Not recorded yet.",
        ),
        not_measured(
            "Relationships formed after human pushes",
            "At least 2",
            "Not recorded yet.",
        ),
        not_measured(
            "Canon contradictions published",
            "0",
            "Checked by the canon checks and by testers: nothing counts them yet.",
        ),
    ]
    decided = published + rejected
    if decided:
        share = Decimal(rejected) / decided
        out.append(
            Criterion(
                "Posts rejected at review",
                "Under 20%",
                f"{share:.0%} ({rejected} of {decided})",
                judge(share < MAX_REJECTED_AT_REVIEW),
                "Posts created in the last 14 days; includes those that expired.",
            )
        )
    else:
        out.append(
            not_measured(
                "Posts rejected at review", "Under 20%", "No post was decided yet."
            )
        )
    out.append(
        not_measured(
            "Prompt tricks that changed a genial's behaviour",
            "0",
            "Found by hand: testers and the team report them.",
        )
    )
    if median_reply_minutes is None:
        out.append(
            not_measured(
                "Median time to a genial's reply",
                "Under 30 minutes in active hours",
                "No genial has replied to a person yet.",
            )
        )
    else:
        out.append(
            Criterion(
                "Median time to a genial's reply",
                "Under 30 minutes in active hours",
                f"{median_reply_minutes:.0f} minutes",
                judge(median_reply_minutes < MAX_MEDIAN_REPLY_MINUTES),
                "Last 14 days, all hours, and only comments a genial answered: unanswered "
                "ones aren't counted.",
            )
        )
    days_in_month = (now.replace(day=28) + timedelta(days=4)).replace(
        day=1
    ) - now.replace(day=1)
    pace = monthly_eur * Decimal(now.day) / Decimal(days_in_month.days)
    out.append(
        Criterion(
            "Spend",
            "Within EUR 200 a month, at its pace",
            f"EUR {month_spend_eur:,.2f} of EUR {pace:,.2f} (day {now.day})",
            judge(month_spend_eur <= pace),
            "This month, real calls only (never demo data).",
            euros=(month_spend_eur, pace),
        )
    )
    return tuple(out)


class PostgresStatsStore:
    def __init__(self, sessions: Sessions, usd_to_eur: Decimal) -> None:
        self._sessions = sessions
        self._rate = usd_to_eur

    async def stats(self, now: datetime) -> Stats:
        today = day_start(now)
        since = today - timedelta(days=DAYS - 1)
        week = today - timedelta(days=6)
        month = today.replace(day=1)
        async with self._sessions() as session:

            async def by_day(column, count_of, *where) -> dict[date, int]:  # type: ignore[no-untyped-def]
                day = cast(func.timezone("UTC", column), Date)
                rows = await session.execute(
                    select(day, count_of).where(column >= since, *where).group_by(day)
                )
                return {d: int(n) for d, n in rows}

            live = CommentRow.deleted_at.is_(None)
            human = await by_day(
                CommentRow.created_at,
                func.count(CommentRow.id),
                live,
                CommentRow.author_is_agent.is_(False),
            )
            agent = await by_day(
                CommentRow.created_at,
                func.count(CommentRow.id),
                live,
                CommentRow.author_is_agent.is_(True),
            )
            # Distinct people a day, over what a person does that is kept (an unlike or an
            # unfollow removes its row, so earlier activity can drop out).
            actions = union_all(
                select(
                    CommentRow.user_id.label("u"), CommentRow.created_at.label("at")
                ).where(CommentRow.user_id.is_not(None), live),
                select(ReactionRow.user_id, ReactionRow.created_at),
                select(FollowRow.user_id, FollowRow.created_at),
                select(SaveRow.user_id, SaveRow.created_at),
                select(CommentLikeRow.user_id, CommentLikeRow.created_at),
                select(ViewRow.user_id, ViewRow.created_at).where(
                    ViewRow.user_id.is_not(None)
                ),
            ).subquery()
            day = cast(func.timezone("UTC", actions.c.at), Date)
            people = {
                d: int(n)
                for d, n in await session.execute(
                    select(day, func.count(func.distinct(actions.c.u)))
                    .where(actions.c.at >= since)
                    .group_by(day)
                )
            }
            points = tuple(
                DayPoint(
                    d,
                    people.get(d, 0),
                    human.get(d, 0),
                    agent.get(d, 0),
                )
                for d in (since.date() + timedelta(days=n) for n in range(DAYS))
            )

            agents = await self._agents(session, since)

            decided = {
                status: int(n)
                for status, n in await session.execute(
                    select(PostRow.status, func.count(PostRow.id))
                    .where(
                        PostRow.status.in_(("published", "rejected")),
                        PostRow.created_at >= since,
                    )
                    .group_by(PostRow.status)
                )
            }
            failed = int(
                await session.scalar(
                    select(func.count(func.distinct(CostEventRow.run_id))).where(
                        CostEventRow.ts >= week,
                        CostEventRow.outcome == "failed",
                        CostEventRow.demo.is_(False),
                    )
                )
                or 0
            )
            reply = CommentRow.__table__.alias("reply")
            parent = CommentRow.__table__.alias("parent")
            delay = func.percentile_cont(0.5).within_group(
                func.extract("epoch", reply.c.created_at - parent.c.created_at)
            )
            median = await session.scalar(
                select(delay)
                .select_from(reply.join(parent, reply.c.parent_id == parent.c.id))
                .where(
                    reply.c.author_is_agent.is_(True),
                    parent.c.author_is_agent.is_(False),
                    reply.c.created_at >= since,
                    reply.c.deleted_at.is_(None),
                    parent.c.deleted_at.is_(None),
                )
            )
            spend_usd = await session.scalar(
                select(func.coalesce(func.sum(CostEventRow.cost_usd), 0)).where(
                    CostEventRow.ts >= month, CostEventRow.demo.is_(False)
                )
            )
        return Stats(
            since=since.date(),
            days=points,
            agents=agents,
            criteria=criteria(
                published=decided.get("published", 0),
                rejected=decided.get("rejected", 0),
                failed_runs_week=failed,
                median_reply_minutes=None if median is None else float(median) / 60,
                month_spend_eur=Decimal(spend_usd or 0) * self._rate,
                now=now,
            ),
        )

    async def _agents(self, session, since: datetime) -> tuple[AgentStat, ...]:  # type: ignore[no-untyped-def]
        posts = (
            select(PostRow.persona_id.label("p"), func.count(PostRow.id).label("n"))
            .where(PostRow.status == "published", PostRow.published_at >= since)
            .group_by(PostRow.persona_id)
            .subquery()
        )
        likes = (
            select(PostRow.persona_id.label("p"), func.count().label("n"))
            .select_from(ReactionRow)
            .join(PostRow, PostRow.id == ReactionRow.post_id)
            .where(ReactionRow.type == "like", ReactionRow.created_at >= since)
            .group_by(PostRow.persona_id)
            .subquery()
        )
        comments = (
            select(PostRow.persona_id.label("p"), func.count().label("n"))
            .select_from(CommentRow)
            .join(PostRow, PostRow.id == CommentRow.post_id)
            .where(
                CommentRow.author_is_agent.is_(False),
                CommentRow.deleted_at.is_(None),
                CommentRow.created_at >= since,
            )
            .group_by(PostRow.persona_id)
            .subquery()
        )
        views = (
            select(PostRow.persona_id.label("p"), func.count().label("n"))
            .select_from(ViewRow)
            .join(PostRow, PostRow.id == ViewRow.post_id)
            .where(ViewRow.created_at >= since)
            .group_by(PostRow.persona_id)
            .subquery()
        )
        handle = PersonaRow.handle
        rows = await session.execute(
            select(
                handle,
                func.coalesce(posts.c.n, 0),
                func.coalesce(likes.c.n, 0),
                func.coalesce(comments.c.n, 0),
                func.coalesce(views.c.n, 0),
            )
            .select_from(PersonaRow)
            .outerjoin(posts, posts.c.p == PersonaRow.id)
            .outerjoin(likes, likes.c.p == PersonaRow.id)
            .outerjoin(comments, comments.c.p == PersonaRow.id)
            .outerjoin(views, views.c.p == PersonaRow.id)
            # Public genials only: an archived one has left the app, a hidden one has no
            # audience yet.
            .where(
                PersonaRow.archived_at.is_(None), PersonaRow.published_at.is_not(None)
            )
            .order_by(handle)
        )
        return tuple(
            AgentStat(h, int(a), int(b), int(c), int(d)) for h, a, b, c, d in rows
        )


# --- Drawing (inline SVG: no script) ---

CHART_WIDTH, CHART_HEIGHT = 1000, 240
CHART_LEFT, CHART_RIGHT, CHART_TOP, CHART_BOTTOM = 44, 8, 12, 26


@dataclass(frozen=True)
class Line:
    name: str
    points: str
    """The polyline's `points`."""
    last: int


@dataclass(frozen=True)
class LineChart:
    width: int
    height: int
    left: int
    right: int
    top_y: int
    bottom_y: int
    lines: tuple[Line, ...]
    top: int
    """What the highest gridline stands for."""
    labels: tuple[tuple[float, str], ...]
    """x and text of the labels under the chart."""


def line_chart(days: tuple[DayPoint, ...]) -> LineChart:
    """Active people, comments by people and comments by agents, a point a day."""
    series = {
        "People active": [d.active_people for d in days],
        "Comments by people": [d.human_comments for d in days],
        "Comments by genials": [d.agent_comments for d in days],
    }
    top = max(max((max(v) for v in series.values()), default=0), 1)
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
        (CHART_LEFT + i * step, f"{d.day:%d %b}")
        for i, d in enumerate(days)
        if i % 2 == 0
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
