"""The App page (ADR 0061): the figures it works out, and what the page shows."""

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

from genai_social.admin.app import create_app
from genai_social.admin.usage import (
    DAYS,
    Cohort,
    Usage,
    UsageDay,
    WatchedGenial,
    WatchedPost,
    cohorts,
    line_chart,
    weekly_active,
)
from tests.test_admin_app import TOKEN, FakeSignaller, FakeStore
from tests.test_admin_costs import EMPTY, FakeCostStore
from tests.test_admin_stats import CAPS

NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)
TODAY = date(2026, 12, 10)


def d(n: int) -> date:
    return TODAY - timedelta(days=n)


def test_a_cohort_counts_who_came_back_after_one_and_seven_days() -> None:
    active = {d(9): {"a", "b", "c"}, d(8): {"a"}, d(2): {"a", "b"}, d(1): {"x"}}
    first = {"a": d(9), "b": d(9), "c": d(9), "x": d(1)}
    found = {c.day: c for c in cohorts(active, first, TODAY, d(29))}
    assert found[d(9)] == Cohort(d(9), 3, 1, None) or found[d(9)].back_after_1 == 1
    # day 7 after d(9) is d(2): a and b were there
    assert found[d(9)].back_after_7 == 2
    # d(1) + 1 day is today: it has come; + 7 days has not
    assert found[d(1)].back_after_1 == 0 and found[d(1)].back_after_7 is None


def test_a_cohort_before_the_window_is_left_out() -> None:
    assert cohorts({}, {"old": d(40)}, TODAY, d(29)) == ()


def test_the_weekly_count_is_distinct_people_over_seven_days() -> None:
    active = {d(0): {"a", "b"}, d(3): {"a", "c"}, d(6): {"d"}, d(7): {"z"}}
    assert weekly_active(active, d(0)) == 4  # a, b, c, d: not z, and a once


def day(n: int, **kw: int) -> UsageDay:
    fields = {
        "daily_active": 2,
        "weekly_active": 3,
        "signups": 1,
        "sessions": 4,
        "minutes": 12,
        "views": 30,
        "likes": 5,
        "comments": 2,
        "shares": 1,
    }
    return UsageDay(day=d(DAYS - 1 - n), **(fields | kw))


def usage(**kw: object) -> Usage:
    fields: dict[str, object] = {
        "since": d(DAYS - 1),
        "days": tuple(day(n) for n in range(DAYS)),
        "cohorts": (Cohort(d(5), 4, 2, None), Cohort(d(10), 6, 3, 1)),
        "posts": (WatchedPost(uuid4(), "nova_chef", "a <b>bold</b> pasta", 40, 9, 3),),
        "genials": (WatchedGenial("nova_chef", 40, 17),),
        "sessions_closed": 2,
        "sessions_open": 1,
    }
    return Usage(**(fields | kw))  # type: ignore[arg-type]


class FakeUsage:
    def __init__(self, found: Usage) -> None:
        self.found = found

    async def usage(self, now: datetime) -> Usage:
        return self.found


def get(found: Usage | None, logged_in: bool = True):  # type: ignore[no-untyped-def]
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        usage=FakeUsage(found) if found else None,
        clock=lambda: NOW,
    )
    headers = {"Authorization": f"Bearer {TOKEN}"} if logged_in else {}
    return TestClient(app, follow_redirects=False).get("/app", headers=headers)


def test_the_page_needs_the_token_and_exists_only_with_a_store() -> None:
    assert get(usage(), logged_in=False).status_code == 303
    assert get(None).status_code == 404


def test_the_headline_figures_use_only_the_cohorts_whose_day_has_come() -> None:
    found = usage()
    assert found.return_after_1 == 5 / 10  # (2 + 3) of (4 + 6)
    assert found.return_after_7 == 1 / 6  # only the older cohort has had 7 days
    assert found.average_session_minutes == (12 * DAYS) / 2


def test_nothing_known_is_a_dash_never_a_zero() -> None:
    found = usage(cohorts=(), sessions_closed=0)
    assert found.return_after_1 is None and found.average_session_minutes is None
    html = get(found).text
    assert "Nobody has been seen yet." in html and "–" in html


def test_the_page_shows_the_figures_charts_and_the_most_watched_escaped() -> None:
    response = get(usage())
    html = response.text
    assert response.status_code == 200
    assert 'href="/app"' in html and '<meta http-equiv="refresh" content="300">' in html
    assert html.count("<polyline") == 3 + 4  # people, then actions
    assert "back after 1 day" in html and "50%" in html and "17%" in html
    assert "@nova_chef" in html and "a &lt;b&gt;bold&lt;/b&gt; pasta" in html
    assert "<b>bold</b>" not in html
    assert "1 have none" in html


def test_a_chart_has_a_point_a_day_on_one_scale() -> None:
    chart = line_chart([d(2), d(1), d(0)], {"a": [0, 5, 10], "b": [10, 0, 0]})
    assert chart.top == 10 and len(chart.lines) == 2
    assert all(len(line.points.split()) == 3 for line in chart.lines)
    assert chart.lines[0].last == 10
