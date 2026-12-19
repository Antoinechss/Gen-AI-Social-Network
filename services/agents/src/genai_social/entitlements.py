"""What a spawned genial may post (ADR 0043, docs/plans/spawn-wiring.md section 5).

Posting is by entitlement only. A genial that was spawned has *lines*: weekly ones (the
ticket's photo, a plan's photos and videos) and one-off credits (Sparks). A post run claims
one line before it spends anything on media; no line with room, no post. This module is the
pure part (the plans, the choice of line, when a genial is due); `db/entitlements.py` keeps
the lines and the claims.

All times are UTC. A weekly line's weeks count from its `valid_from`, not from Monday."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from temporalio import activity

Kind = Literal["photo", "video"]
KINDS: tuple[Kind, ...] = ("photo", "video")
Source = Literal["ticket", "plan", "sparks"]

WEEK = timedelta(days=7)
TICKET_WEEKS = 4
"""The ticket pays for the intro and one photo a week for this many weeks, counted from the
owner's approval of the intro (decided 2026-12-12)."""

PLANS: dict[str, dict[Kind, int]] = {
    "alive": {"photo": 2},
    "active": {"photo": 4, "video": 1},
    "star": {"photo": 7, "video": 3},
    "superstar": {"photo": 7, "video": 7},
}
"""Posts a week by plan (the owner's pricing: Star is a photo a day and 3 videos a week,
Superstar a photo and a video a day)."""


@dataclass(frozen=True)
class Grant:
    """A line to write."""

    kind: Kind
    source: Source
    source_ref: str
    valid_from: datetime
    valid_until: datetime | None
    per_week: int | None = None
    credits: int | None = None


@dataclass(frozen=True)
class Line:
    """A line as it stands now: what is left in its current week, or of its credits."""

    id: UUID
    kind: Kind
    weekly: bool
    left: int
    per_week: int = 0


def ticket_grants(spawn_id: UUID, approved_at: datetime) -> list[Grant]:
    return [
        Grant(
            kind="photo",
            source="ticket",
            source_ref=str(spawn_id),
            valid_from=approved_at,
            valid_until=approved_at + WEEK * TICKET_WEEKS,
            per_week=1,
        )
    ]


def plan_grants(
    plan: str, start: datetime, until: datetime, ref: str | None = None
) -> list[Grant]:
    """The lines of a plan for the time it is paid for (the API writes them when a plan
    starts; the renewal writes the next ones)."""
    return [
        Grant(
            kind=kind,
            source="plan",
            source_ref=ref or plan,
            valid_from=start,
            valid_until=until,
            per_week=count,
        )
        for kind, count in PLANS[plan].items()
    ]


def sparks_grant(kind: Kind, ref: str, now: datetime) -> Grant:
    """One extra post, on top of the plan."""
    return Grant(
        kind=kind,
        source="sparks",
        source_ref=ref,
        valid_from=now,
        valid_until=None,
        credits=1,
    )


def week_of(valid_from: datetime, now: datetime) -> tuple[datetime, datetime]:
    """The 7-day window of a weekly line that `now` is in."""
    index = max(0, (now - valid_from) // WEEK)
    start = valid_from + WEEK * index
    return start, start + WEEK


def choose(lines: Sequence[Line], big: bool | None = None) -> Line | None:
    """The line the next post is taken from. A Sparks credit first (it was paid for to be
    posted soon). Then a big moment of the story gets a video if one is left this week, and
    any other post only once more videos than photos are left, so that the videos are not all
    left for the end (ADR 0064). Without a story (`big` is None), a video as soon as as many
    are left."""
    open_lines = [line for line in lines if line.left > 0]
    credits = [line for line in open_lines if not line.weekly]
    if credits:
        return min(credits, key=lambda line: (line.kind != "video", str(line.id)))
    weekly = [line for line in open_lines if line.weekly]
    left = {k: sum(line.left for line in weekly if line.kind == k) for k in KINDS}
    spare = left["video"] - left["photo"]
    video = spare > 0 if big is False else big or spare >= 0
    first: Kind = "video" if video else "photo"
    for kind in (first, "photo" if first == "video" else "video"):
        of_kind = [line for line in weekly if line.kind == kind]
        if of_kind:
            return min(of_kind, key=lambda line: str(line.id))
    return None


@dataclass(frozen=True)
class Standing:
    """Where a genial stands, for deciding if it is due."""

    left: int
    """Posts it may still make now, weekly and credits together."""
    credits: int
    per_week: int
    """Posts a week all its running weekly lines allow."""
    last_try: datetime | None
    """When it last claimed, released claims included: a run that was dropped doesn't make
    it try again at once."""
    retry: bool = False
    """Its latest post run was lost a few hours ago and has not had its second try: that one
    doesn't wait for the posts to be spread over the day (ADR 0056)."""


RETRY_HOURS = 6
"""A lost post is planned again once, if it was lost this recently."""


def lost_post_retry(runs: Sequence[tuple[str, datetime]], now: datetime) -> bool:
    """`runs`: the outcome and end of a genial's latest post runs, newest first. The newest was
    lost (dropped) not long ago, and the one before it was not a lost one just before it: a
    lost post gets one more try, never a loop."""
    if not runs or runs[0][0] != "dropped":
        return False
    lost_at = runs[0][1]
    if now - lost_at > timedelta(hours=RETRY_HOURS):
        return False
    if len(runs) > 1 and runs[1][0] == "dropped":
        return lost_at - runs[1][1] > timedelta(hours=RETRY_HOURS)
    return True


def posts_per_day(standing: Standing) -> int:
    return max(1, math.ceil(standing.per_week / 7))


def in_window(now: datetime, window: tuple[int, int]) -> bool:
    """`window` is `active_hours_utc`: [start, end), overnight when start > end, the whole
    day when they are equal."""
    start, end = window
    hour = now.hour
    if start == end:
        return True
    return start <= hour < end if start < end else hour >= start or hour < end


def window_hours(window: tuple[int, int]) -> int:
    start, end = window
    return (end - start) % 24 or 24


def due(standing: Standing, now: datetime, window: tuple[int, int]) -> bool:
    """Whether a post run starts for this genial now: it has room, it is inside its active
    hours, and its last try was long enough ago for its posts to be spread over the day. A
    Sparks credit goes at the next free slot, so within a day of its purchase."""
    if standing.left <= 0 or not in_window(now, window):
        return False
    if standing.last_try is None or standing.retry:
        return True
    slot = timedelta(hours=window_hours(window) / posts_per_day(standing))
    return now - standing.last_try >= slot


def run_key(persona_id: UUID) -> str:
    """What names a post run's claim: the workflow and the run of the calling activity (a
    rewound plan asks again under the same key). Outside Temporal, one per genial."""
    if activity.in_activity():
        info = activity.info()
        return f"{info.workflow_id}/{info.workflow_run_id}"
    return f"local/{persona_id}"
