"""The popularity formula and its rules, without a database (ADR 0073, ADR 0079)."""

import math
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from platform_api.popularity import (
    Action,
    Actor,
    Kind,
    Standing,
    compute,
    news,
    shown,
    smooth,
    tier,
)

NOW = datetime(2026, 12, 23, 12, tzinfo=UTC)
OLD = NOW - timedelta(days=60)


def people(n: int, **actor: object) -> dict[UUID, Actor]:
    return {
        uuid4(): Actor(
            created_at=actor.get("created_at", OLD),  # type: ignore[arg-type]
            confirmed=bool(actor.get("confirmed", True)),
            owner=bool(actor.get("owner", False)),
            owner_device=bool(actor.get("owner_device", False)),
        )
        for _ in range(n)
    }


def view(
    user: UUID, at: datetime = NOW, post: UUID | None = None, ms: int = 3000
) -> Action:
    return Action(user, "view", at, post or POST, ms, "video")


def act(user: UUID, kind: Kind, at: datetime = NOW, post: UUID | None = None) -> Action:
    return Action(user, kind, at, post or POST)


POST = uuid4()


def test_nothing_at_all_scores_zero() -> None:
    score = compute(NOW, [], {}, 0)
    assert (score.reach, score.engagement, score.activity) == (0, 0, 0)
    assert score.momentum == 0
    assert score.raw == 0


def test_views_alone_or_posts_alone_give_no_momentum() -> None:
    crowd = people(3)
    score = compute(NOW, [view(u) for u in crowd], crowd, 3)
    assert (score.this_week, score.last_week) == (0, 0)
    assert score.momentum == 0
    assert score.reach > 0 and score.activity == pytest.approx(3 / 7)


def test_one_action_in_either_week_brings_the_formula_back() -> None:
    crowd = people(1)
    [user] = crowd
    now = compute(NOW, [act(user, "like")], crowd, 0)
    assert now.momentum == pytest.approx(0.5 + 1 / 20)
    before = compute(NOW, [act(user, "like", NOW - timedelta(days=10))], crowd, 0)
    assert before.momentum == pytest.approx(0.5 - 1 / 20)


def test_the_formula_on_known_numbers() -> None:
    crowd = people(100)
    users = list(crowd)
    actions = [view(user) for user in users]
    actions += [act(user, "like") for user in users[:10]]  # W = 10 now
    actions += [act(users[0], "comment")]  # + 3
    actions += [act(users[1], "save"), act(users[2], "repost"), act(users[3], "follow")]
    score = compute(NOW, actions, crowd, active_days=4)
    assert score.viewers == pytest.approx(100)
    assert score.reach == pytest.approx(math.log10(101) / 5)
    assert score.weighted == pytest.approx(10 + 3 + 4 + 5 + 6)
    assert score.engagement == 1  # 28 / (0.20 x 100) is past 1
    assert score.momentum == 1  # 0.5 + 28 / 20, clamped
    assert score.activity == pytest.approx(4 / 7)
    expected = 100 * (
        0.35 * score.reach + 0.35 * score.engagement + 0.15 * 1 + 0.15 * 4 / 7
    )
    assert score.raw == pytest.approx(expected)


def test_views_and_actions_fade_with_a_half_life_of_three_and_a_half_days() -> None:
    crowd = people(2)
    first, second = crowd
    half = NOW - timedelta(days=3.5)
    score = compute(NOW, [view(first, half), act(second, "like", half)], crowd, 0)
    assert score.viewers == pytest.approx(0.5)
    assert score.weighted == pytest.approx(0.5)
    assert score.this_week == pytest.approx(1)  # momentum doesn't fade


def test_a_viewer_counts_once_by_their_latest_view() -> None:
    crowd = people(1)
    (user,) = crowd
    views = [view(user, NOW - timedelta(days=d), uuid4()) for d in (0.0, 1, 2, 3)]
    assert compute(NOW, views, crowd, 0).viewers == pytest.approx(1)


def test_momentum_compares_this_week_with_last_week() -> None:
    crowd = people(30)
    users = list(crowd)
    last = NOW - timedelta(days=10)
    actions = [act(u, "like", last, uuid4()) for u in users[:20]]  # last week 20
    actions += [act(u, "like", NOW, uuid4()) for u in users[:10]]  # this week 10
    score = compute(NOW, actions, crowd, 0)
    assert (score.this_week, score.last_week) == (10, 20)
    assert score.momentum == pytest.approx(0.5 + (10 - 20) / 40)
    # Older than two weeks: not read at all.
    gone = compute(NOW, [act(users[0], "like", NOW - timedelta(days=15))], crowd, 0)
    assert (gone.this_week, gone.last_week) == (0, 0)


@pytest.mark.parametrize(
    ("actor", "reason"),
    [
        ({"owner": True}, "owner"),
        ({"owner_device": True}, "owner_device"),
        ({"confirmed": False}, "unconfirmed"),
        ({"created_at": NOW - timedelta(hours=23)}, "new_account"),
    ],
)
def test_untrusted_people_do_not_count(actor: dict[str, object], reason: str) -> None:
    crowd = people(1, **actor)
    (user,) = crowd
    score = compute(NOW, [view(user), act(user, "like")], crowd, 0)
    assert (score.viewers, score.weighted) == (0, 0)
    assert score.excluded == {reason: 2}


def test_an_account_counts_from_its_first_day_on() -> None:
    crowd = people(1, created_at=NOW - timedelta(hours=30))
    (user,) = crowd
    early = act(user, "like", NOW - timedelta(hours=10), uuid4())  # 20 h old then
    later = act(user, "like", NOW, uuid4())
    score = compute(NOW, [early, later], crowd, 0)
    assert score.this_week == 1
    assert score.excluded == {"new_account": 1}


def test_one_like_save_and_repost_per_person_and_post() -> None:
    crowd = people(1)
    (user,) = crowd
    actions = [act(user, kind) for kind in ("like", "save", "repost") for _ in range(3)]
    score = compute(NOW, actions, crowd, 0)
    assert score.this_week == 1 + 4 + 5
    assert score.excluded == {"repeat": 6}


def test_at_most_three_comments_a_day_per_person() -> None:
    crowd = people(1)
    (user,) = crowd
    today = [
        act(user, "comment", NOW - timedelta(minutes=m), uuid4()) for m in range(5)
    ]
    yesterday = [
        act(user, "comment", NOW - timedelta(days=1, minutes=m)) for m in range(2)
    ]
    score = compute(NOW, today + yesterday, crowd, 0)
    assert score.this_week == 3 * (3 + 2)
    assert score.excluded == {"repeat": 2}


def test_views_are_one_per_person_post_and_day_and_long_enough() -> None:
    crowd = people(1)
    (user,) = crowd
    picture = uuid4()
    actions = [
        view(user, NOW - timedelta(minutes=1)),
        view(user, NOW),  # the same post, the same day
        view(user, NOW, uuid4(), ms=1999),  # a video needs 2 s
        Action(user, "view", NOW, picture, 1000, "image"),  # a picture 1 s
        Action(user, "view", NOW, uuid4(), 999, "image"),
    ]
    score = compute(NOW, actions, crowd, 0)
    assert score.viewers == pytest.approx(1)
    assert score.excluded == {"repeat": 1, "short_view": 2}


def test_a_burst_of_new_accounts_is_damped() -> None:
    young = NOW - timedelta(days=2)
    crowd = people(10, created_at=young)
    burst = [
        act(user, "like", NOW - timedelta(seconds=i)) for i, user in enumerate(crowd)
    ]
    score = compute(NOW, burst, crowd, 0)
    assert score.this_week == pytest.approx(5)  # 10 accounts, each for 5/10
    assert score.excluded == {"damped": 10}
    # Five are no burst, and older accounts are never damped.
    few = dict(list(crowd.items())[:5])
    assert compute(NOW, burst[:5], few, 0).this_week == 5
    old = people(10)
    likes = [act(user, "like") for user in old]
    assert compute(NOW, likes, old, 0).this_week == 10


def test_engagement_and_reach_stop_at_one() -> None:
    crowd = people(1)
    (user,) = crowd
    actions = [view(user), *(act(user, kind) for kind in ("like", "save", "repost"))]
    assert compute(NOW, actions, crowd, 9).engagement == 1
    assert compute(NOW, actions, crowd, 9).activity == 1


def test_the_score_moves_a_fifth_of_the_way_and_is_shown_rounded() -> None:
    assert smooth(None, 42.4) == 42.4
    assert smooth(50, 60) == pytest.approx(52)
    exact = 50.0
    for _ in range(5):  # a small rise still adds up: it isn't rounded away
        exact = smooth(exact, 52)
    assert shown(exact) == 51
    assert (shown(49.5), shown(49.49), shown(-1), shown(101)) == (50, 49, 0, 100)


# --- Tiers and the owners' news (ADR 0079) ---


@pytest.mark.parametrize(
    ("score", "expected"),
    [(0, "rising"), (29, "rising"), (30, "hot"), (49, "hot"), (50, "star")]
    + [(69, "star"), (70, "icon"), (100, "icon")],
)
def test_the_tiers_are_cut_at_30_50_and_70(score: int, expected: str) -> None:
    assert tier(score) == expected


def board(*genials: tuple[UUID, int]) -> dict[UUID, Standing]:
    """Genials in rank order, with their scores."""
    return {
        genial: Standing(rank=rank, score=score)
        for rank, (genial, score) in enumerate(genials, start=1)
    }


def test_entering_a_top_is_told_once_and_only_the_best_top() -> None:
    mine, others = uuid4(), [uuid4() for _ in range(11)]
    before = board(*((o, 60) for o in others), (mine, 40))
    now = board((mine, 45), *((o, 40) for o in others[:2]))
    (found,) = news(before, now, [mine], recent=set())
    assert (found.kind, found.top, found.rank) == ("rank", 1, 1)
    assert news(before, now, [mine], recent={found.key}) == []  # told lately
    staying = board(*((o, 60) for o in others), (mine, 40))
    assert news(staying, staying, [mine], recent=set()) == []


def test_a_new_genial_in_the_top_10_is_told_but_nothing_without_an_hour_before() -> (
    None
):
    mine, other = uuid4(), uuid4()
    now = board((other, 50), (mine, 40))
    assert [n.top for n in news(board((other, 50)), now, [mine], set())] == [3]
    assert news({}, now, [mine], set()) == []


def test_a_tier_up_is_told_and_a_tier_down_is_not() -> None:
    mine = uuid4()
    (up,) = news(board((mine, 49)), board((mine, 50)), [mine], set())
    assert (up.kind, up.tier) == ("tier", "star")
    assert news(board((mine, 50)), board((mine, 49)), [mine], set()) == []


def test_an_overtake_is_the_genial_now_just_above_that_was_below() -> None:
    mine, rival, top = uuid4(), uuid4(), uuid4()
    before = board((top, 80), (mine, 60), (rival, 55))
    now = board((top, 80), (rival, 61), (mine, 60))
    (found,) = news(before, now, [mine], set())
    assert (found.kind, found.other_id, found.rank) == ("overtaken", rival, 3)
    # The one just above was above already: no overtake.
    assert news(before, board((top, 80), (mine, 60), (rival, 55)), [mine], set()) == []
    # Nothing for genials nobody owns here.
    assert news(before, now, [], set()) == []
