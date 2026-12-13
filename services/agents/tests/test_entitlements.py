"""What a spawned genial may post (ADR 0043): the plans, the choice of line, when a genial is
due, the limits of its daily life, and its schedules. All offline."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from genai_social.agents.reasoning.ports import BudgetExceeded
from genai_social.agents.workflows.schedules import (
    ENTITLED_POSTS_SCHEDULE_ID,
    build_platform_schedules,
    build_schedules,
)
from genai_social.entitlements import (
    PLANS,
    TICKET_WEEKS,
    WEEK,
    Line,
    Standing,
    choose,
    due,
    in_window,
    plan_grants,
    sparks_grant,
    ticket_grants,
    week_of,
)
from genai_social.llm.budget import (
    BudgetLimits,
    CostReservation,
    Spent,
    check_limits,
    is_post_run,
    month_start,
)
from tests.helpers import persona_with

START = datetime(2026, 12, 14, 9, tzinfo=UTC)  # a Monday


# --- The lines ---


def test_the_ticket_is_a_photo_a_week_for_four_weeks_from_the_approval() -> None:
    sid = uuid4()
    [line] = ticket_grants(sid, START)
    assert (line.kind, line.per_week, line.source) == ("photo", 1, "ticket")
    assert (line.valid_from, line.valid_until) == (START, START + WEEK * TICKET_WEEKS)
    assert line.source_ref == str(sid)


@pytest.mark.parametrize(
    ("plan", "photos", "videos"),
    [("alive", 2, 0), ("active", 4, 1), ("star", 7, 3), ("superstar", 7, 7)],
)
def test_the_plans_are_the_ones_of_the_pricing(
    plan: str, photos: int, videos: int
) -> None:
    lines = plan_grants(plan, START, START + timedelta(days=30))
    got = {line.kind: line.per_week for line in lines}
    assert got == {k: v for k, v in (("photo", photos), ("video", videos)) if v}
    assert PLANS[plan] == got


def test_sparks_are_one_credit_with_no_end() -> None:
    line = sparks_grant("video", "purchase-1", START)
    assert (line.credits, line.per_week, line.valid_until) == (1, None, None)
    assert line.source == "sparks"


def test_weeks_count_from_the_start_of_the_line() -> None:
    begin = datetime(2026, 12, 16, 15, tzinfo=UTC)  # a Wednesday
    assert week_of(begin, begin) == (begin, begin + WEEK)
    later = begin + timedelta(days=9)
    assert week_of(begin, later) == (begin + WEEK, begin + WEEK * 2)


# --- Which line the next post comes from ---


def line(kind: str, left: int, *, weekly: bool = True) -> Line:
    return Line(uuid4(), kind, weekly, left, 1)  # type: ignore[arg-type]


def test_nothing_is_left_nothing_is_chosen() -> None:
    assert choose([]) is None
    assert choose([line("photo", 0), line("video", 0, weekly=False)]) is None


def test_a_sparks_credit_goes_before_the_weeks_lines() -> None:
    credit = line("video", 1, weekly=False)
    assert choose([line("photo", 3), credit]) == credit


def test_a_video_goes_when_there_are_as_many_left_as_photos_else_a_photo() -> None:
    photos, videos = line("photo", 4), line("video", 1)
    assert choose([photos, videos]) == photos  # the videos are not all left to the end
    assert choose([line("photo", 1), videos]) == videos
    assert choose([line("photo", 0), videos]) == videos
    assert choose([photos, line("video", 0)]) == photos


# --- When a genial is due ---

DAY = (8, 22)  # active 08:00-22:00 UTC, 14 hours


def standing(
    left: int = 1, per_week: int = 1, last: datetime | None = None
) -> Standing:
    return Standing(left=left, credits=0, per_week=per_week, last_try=last)


def at(hour: int) -> datetime:
    return START.replace(hour=hour)


@pytest.mark.parametrize(
    ("window", "hour", "inside"),
    [((8, 22), 8, True), ((8, 22), 22, False), ((22, 6), 23, True),
     ((22, 6), 5, True), ((22, 6), 12, False), ((0, 0), 3, True)],
)  # fmt: skip
def test_the_active_hours(window: tuple[int, int], hour: int, inside: bool) -> None:
    assert in_window(at(hour), window) is inside


def test_a_genial_with_room_is_due_inside_its_hours_only() -> None:
    assert due(standing(), at(10), DAY)
    assert not due(standing(), at(3), DAY)
    assert not due(standing(left=0), at(10), DAY)


def test_its_posts_are_spread_over_the_day() -> None:
    # 14 posts a week: two a day, 7 hours apart in a 14-hour window.
    busy = standing(left=10, per_week=14, last=at(8))
    assert not due(busy, at(12), DAY)
    assert due(busy, at(15), DAY)
    # One a week: the slot is the whole window, so one try a day at most.
    few = standing(left=1, per_week=1, last=at(8))
    assert not due(few, at(21), DAY)
    assert due(few, at(8) + timedelta(days=1), DAY)


# --- The limits of its daily life ---

LIMITS = BudgetLimits(
    global_daily_eur=Decimal(15),
    persona_daily_eur=Decimal(6),
    media_weekly_eur=Decimal(45),
    usd_to_eur=Decimal(1),
    spawned_monthly_eur=Decimal("0.50"),
)


def reservation(
    usd: str, workflow_id: str | None, category: str = "llm"
) -> CostReservation:
    return CostReservation(
        call_id=uuid4(),
        ts=START,
        category=category,  # type: ignore[arg-type]
        provider="p",
        model="m",
        tier=None,
        persona_id=UUID(int=1),
        workflow_id=workflow_id,
        run_id="r",
        step="Reply",
        worst_case_usd=Decimal(usd),
        langfuse_trace_id=None,
        limits=LIMITS,
    )


def test_a_post_run_is_told_by_its_workflow_id() -> None:
    assert is_post_run("post-livia-2026-12-14") and is_post_run("post-livia")
    assert not is_post_run("engage-livia-2026") and not is_post_run(None)


def test_the_months_start() -> None:
    assert month_start(datetime(2026, 12, 31, 23, tzinfo=UTC)) == datetime(
        2026, 12, 1, tzinfo=UTC
    )


def test_a_spawned_genials_daily_life_has_a_monthly_cap() -> None:
    reply = reservation("0.10", "engage-livia-1")
    check_limits(reply, Spent(Decimal(0), Decimal(0), Decimal(0), spawned=True))
    near = Spent(
        Decimal(0),
        Decimal(0),
        Decimal(0),
        spawned=True,
        daily_life_month=Decimal("0.45"),
    )
    with pytest.raises(BudgetExceeded, match="spawned genial monthly"):
        check_limits(reply, near)


def test_a_spawned_genial_has_no_daily_or_media_budget_of_its_own() -> None:
    # A post run's calls (a video costs USD 3.9) meet neither the persona's day nor the
    # agents' week: its entitlement paid for the post.
    rich = Spent(
        Decimal(1),
        Decimal(100),
        Decimal(100),
        spawned=True,
        daily_life_month=Decimal(9),
    )
    check_limits(reservation("3.9", "post-livia", "video"), rich)
    # The agents' own limits are the same as ever.
    with pytest.raises(BudgetExceeded, match="persona daily"):
        check_limits(
            reservation("3.9", "post-eli", "video"), replace(rich, spawned=False)
        )


def test_the_global_daily_budget_still_stops_a_spawned_genial() -> None:
    full = Spent(Decimal(15), Decimal(0), Decimal(0), spawned=True)
    with pytest.raises(BudgetExceeded, match="global daily"):
        check_limits(reservation("0.10", "post-livia"), full)


# --- Its schedules ---


def test_a_spawned_genial_has_daily_life_schedules_and_no_post_schedule() -> None:
    persona = persona_with(handle="livia")
    assert sorted(build_schedules(persona)) == [
        "engage-livia",
        "post-livia",
        "reflect-livia",
    ]
    assert sorted(build_schedules(persona, entitled=True)) == [
        "engage-livia",
        "reflect-livia",
    ]


def test_the_entitled_posts_schedule_is_a_platform_one() -> None:
    schedules = build_platform_schedules()
    assert ENTITLED_POSTS_SCHEDULE_ID in schedules
    assert not schedules[ENTITLED_POSTS_SCHEDULE_ID].state.paused
