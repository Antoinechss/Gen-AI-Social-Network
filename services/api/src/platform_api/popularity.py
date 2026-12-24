"""A genial's popularity score, from what trusted people did (ADR 0073). Pure: no database.

    score = 100 × (0.35·Reach + 0.35·Engagement + 0.15·Momentum + 0.15·Activity)

Reach = min(1, log10(1 + V) / 5), with V the trusted people who watched over 7 days, each
once, weighted by how recent their latest view is (half-life 3.5 days). Engagement =
min(1, W / (0.20·V)), with W = likes + 3·comments + 4·saves + 5·reposts + 6·new follows by
trusted people, each weighted the same way (0 without viewers). Momentum = clamp(0.5 +
(W this week − W last week) / (2·max(W last week, 10)), 0, 1), without the decay, and 0 when
both weeks are empty. Activity =
min(1, days with a published post in the last 14 / 7).

Only trusted people count: a confirmed email, an account at least 24 hours old when it acted,
not the genial's owner, and no account seen on one of the owner's devices. Genials are not
accounts, so they never count. One like, save or repost per person and post, at most 3
comments per person and genial a day, one view per person, post and day, watched for at
least 2 s (video) or 1 s (picture). A burst of new accounts (more than BURST_ACCOUNTS
accounts younger than 7 days acting on one genial within 10 minutes of each other) is
damped: each of their actions counts for BURST_ACCOUNTS / n.

The score shown moves a fifth of the way to the new value each hour (`smooth`).

Round 2 (ADR 0079): the score's tier (`tier`), and the owners' news about their genials'
places in the leaderboard (`news`).
"""

import math
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

type Kind = Literal["view", "like", "comment", "save", "repost", "follow"]

WEIGHTS: Mapping[Kind, float] = {
    "like": 1,
    "comment": 3,
    "save": 4,
    "repost": 5,
    "follow": 6,
}
REACH, ENGAGEMENT, MOMENTUM, ACTIVITY = 0.35, 0.35, 0.15, 0.15
HALF_LIFE = timedelta(days=3.5)
WEEK = timedelta(days=7)
WINDOW = 2 * WEEK
"""How far back actions are read: this week and last week, for Momentum."""
ACTIVE_DAYS = 14
TRUSTED_AFTER = timedelta(hours=24)
NEW_ACCOUNT = timedelta(days=7)
BURST_WINDOW = timedelta(minutes=10)
BURST_ACCOUNTS = 5
COMMENTS_PER_DAY = 3
MIN_WATCH_MS = {"video": 2000, "image": 1000}
SMOOTHING = 0.2

type Reason = Literal[
    "owner",
    "owner_device",
    "unconfirmed",
    "new_account",
    "short_view",
    "repeat",
    "damped",
]


@dataclass(frozen=True)
class Actor:
    """A person who acted, as the score sees them."""

    created_at: datetime
    confirmed: bool
    owner: bool = False
    owner_device: bool = False
    """Seen on one of the owner's devices."""


@dataclass(frozen=True)
class Action:
    user_id: UUID
    kind: Kind
    at: datetime
    post_id: UUID | None = None
    watch_ms: int | None = None
    """Views only."""
    post_format: str | None = None
    """Views only: `video` or `image`."""


@dataclass(frozen=True)
class Score:
    raw: float
    """0 to 100, before smoothing."""
    reach: float
    engagement: float
    momentum: float
    activity: float
    viewers: float
    """V."""
    weighted: float
    """W, with the decay."""
    this_week: float
    last_week: float
    active_days: int
    excluded: dict[str, int] = field(default_factory=dict)
    """Actions left out, by reason (`damped` ones count, for less)."""


def _decay(age: timedelta) -> float:
    return float(0.5 ** (age / HALF_LIFE))


def _trust(action: Action, actor: Actor | None) -> Reason | None:
    """Why this action doesn't count, or None."""
    if actor is None:
        return "unconfirmed"  # no account left: nothing to trust
    if actor.owner:
        return "owner"
    if actor.owner_device:
        return "owner_device"
    if not actor.confirmed:
        return "unconfirmed"
    if action.at - actor.created_at < TRUSTED_AFTER:
        return "new_account"
    return None


def _counted(
    actions: Iterable[Action], actors: Mapping[UUID, Actor], excluded: dict[str, int]
) -> list[Action]:
    """The actions that count, oldest first: trusted, and within the limits."""
    kept: list[Action] = []
    seen: set[tuple[object, ...]] = set()
    comments: dict[tuple[UUID, object], int] = defaultdict(int)
    for action in sorted(actions, key=lambda a: (a.at, str(a.user_id))):
        reason = _trust(action, actors.get(action.user_id))
        if reason is None and action.kind == "view":
            least = MIN_WATCH_MS.get(action.post_format or "", MIN_WATCH_MS["video"])
            if (action.watch_ms or 0) < least:
                reason = "short_view"
        if reason is None:
            day = action.at.date()
            if action.kind == "view":
                key: tuple[object, ...] = ("view", action.user_id, action.post_id, day)
            elif action.kind == "follow":
                key = ("follow", action.user_id)
            elif action.kind == "comment":
                comments[(action.user_id, day)] += 1
                key = ("comment", action.user_id, day, comments[(action.user_id, day)])
                if comments[(action.user_id, day)] > COMMENTS_PER_DAY:
                    reason = "repeat"
            else:
                key = (action.kind, action.user_id, action.post_id)
            if reason is None and key in seen:
                reason = "repeat"
            seen.add(key)
        if reason is not None:
            excluded[reason] = excluded.get(reason, 0) + 1
            continue
        kept.append(action)
    return kept


def _damping(
    actions: list[Action], actors: Mapping[UUID, Actor], excluded: dict[str, int]
) -> list[float]:
    """Each action's share: 1, or less in a burst of new accounts. The crowd of a new
    account's action is the new accounts that acted within BURST_WINDOW of it, on either
    side: a sliding window, so a burst can't hide across a boundary. `actions` are oldest
    first."""
    young = [
        (action.at, action.user_id)
        for action in actions
        if action.at - actors[action.user_id].created_at < NEW_ACCOUNT
    ]
    times = [at for at, _ in young]
    shares = []
    for action in actions:
        if action.at - actors[action.user_id].created_at >= NEW_ACCOUNT:
            shares.append(1.0)
            continue
        low = bisect_left(times, action.at - BURST_WINDOW)
        high = bisect_right(times, action.at + BURST_WINDOW)
        crowd = len({user for _, user in young[low:high]})
        if crowd > BURST_ACCOUNTS:
            shares.append(BURST_ACCOUNTS / crowd)
            excluded["damped"] = excluded.get("damped", 0) + 1
        else:
            shares.append(1.0)
    return shares


def compute(
    now: datetime,
    actions: Iterable[Action],
    actors: Mapping[UUID, Actor],
    active_days: int,
) -> Score:
    """The score at `now` from the last 14 days' actions on one genial and the number of
    days in the last 14 on which it published a post."""
    excluded: dict[str, int] = {}
    recent = [a for a in actions if now - WINDOW < a.at <= now]
    kept = _counted(recent, actors, excluded)
    shares = _damping(kept, actors, excluded)

    latest: dict[UUID, float] = {}
    weighted = this_week = last_week = 0.0
    for action, share in zip(kept, shares, strict=True):
        age = now - action.at
        if action.kind == "view":
            if age <= WEEK:
                fresh = share * _decay(age)
                latest[action.user_id] = max(latest.get(action.user_id, 0.0), fresh)
            continue
        value = WEIGHTS[action.kind] * share
        if age <= WEEK:
            weighted += value * _decay(age)
            this_week += value
        else:
            last_week += value
    viewers = sum(latest.values())

    reach = min(1.0, math.log10(1 + viewers) / 5)
    engagement = min(1.0, weighted / (0.20 * viewers)) if viewers > 0 else 0.0
    # Nothing in either week: no momentum, so an untouched genial scores 0 (owner, 2026-12-23).
    momentum = (
        0.0
        if this_week == 0 and last_week == 0
        else min(
            1.0, max(0.0, 0.5 + (this_week - last_week) / (2 * max(last_week, 10)))
        )
    )
    activity = min(1.0, active_days / 7)
    raw = 100 * (
        REACH * reach
        + ENGAGEMENT * engagement
        + MOMENTUM * momentum
        + ACTIVITY * activity
    )
    return Score(
        raw=raw,
        reach=reach,
        engagement=engagement,
        momentum=momentum,
        activity=activity,
        viewers=viewers,
        weighted=weighted,
        this_week=this_week,
        last_week=last_week,
        active_days=active_days,
        excluded=excluded,
    )


def smooth(previous: float | None, raw: float) -> float:
    """The new exact score: a fifth of the way from the previous one. A genial's first
    score is its raw one, so a new genial doesn't start from 0. The shown score rounds
    this, and the next hour starts from it unrounded, so small changes still add up."""
    if previous is None:
        return raw
    return (1 - SMOOTHING) * previous + SMOOTHING * raw


def shown(exact: float) -> int:
    """The score people see: rounded half up, within 0 to 100."""
    return max(0, min(100, math.floor(exact + 0.5)))


# --- Tiers and the owners' news (ADR 0079) ---

type Tier = Literal["rising", "hot", "star", "icon"]

TIERS: tuple[tuple[int, Tier], ...] = (
    (70, "icon"),
    (50, "star"),
    (30, "hot"),
    (0, "rising"),
)
"""The cut-offs, highest first: a score of at least the number is in that tier. Here, not
in the app, so they can change without an app update."""
_LEVELS: tuple[Tier, ...] = tuple(name for _, name in reversed(TIERS))


def tier(score: int) -> Tier:
    return next(name for least, name in TIERS if score >= least)


type NewsKind = Literal["rank", "tier", "overtaken"]

TOPS = (1, 3, 10)
NEWS_AGAIN = timedelta(days=7)
"""A top entered or a tier reached is not told again for that genial within this."""
OVERTAKEN_AGAIN = timedelta(days=1)
"""At most one overtake told per genial within this."""


@dataclass(frozen=True)
class Standing:
    """A genial's place in one hour's leaderboard."""

    rank: int
    score: int


@dataclass(frozen=True)
class News:
    persona_id: UUID
    kind: NewsKind
    rank: int
    top: int | None = None
    tier: Tier | None = None
    other_id: UUID | None = None
    """For an overtake: the genial now just above."""

    @property
    def key(self) -> tuple[UUID, NewsKind, int | str | None]:
        """What is not told twice: the genial, the kind and the top or tier (an overtake:
        any)."""
        return (self.persona_id, self.kind, self.top or self.tier)


def news(
    before: Mapping[UUID, Standing],
    now: Mapping[UUID, Standing],
    owned: Iterable[UUID],
    recent: Collection[tuple[UUID, NewsKind, int | str | None]],
) -> list[News]:
    """What the owners of `owned` hear about from one hour to the next (`before` is the
    hour before, `now` this one): a genial that entered the top 10, 3 or 1 (only the best
    at once, and also on its first hour); a tier up (nothing on a tier down); and an
    overtake (the genial now just above was below it the hour before). Nothing without an
    hour before, and nothing whose key is in `recent` (told lately)."""
    if not before:
        return []
    at_rank = {standing.rank: genial for genial, standing in now.items()}
    found: list[News] = []
    for genial in owned:
        mine, was = now.get(genial), before.get(genial)
        if mine is None:
            continue
        tops = [t for t in TOPS if mine.rank <= t and (was is None or was.rank > t)]
        if tops:
            found.append(News(genial, "rank", mine.rank, top=min(tops)))
        if was is None:
            continue
        reached = tier(mine.score)
        if _LEVELS.index(reached) > _LEVELS.index(tier(was.score)):
            found.append(News(genial, "tier", mine.rank, tier=reached))
        above = at_rank.get(mine.rank - 1)
        then = before.get(above) if above is not None else None
        if then is not None and then.rank > was.rank:
            found.append(News(genial, "overtaken", mine.rank, other_id=above))
    return [item for item in found if item.key not in recent]
