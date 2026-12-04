"""The Stats page (issue #104) over a fake store: criteria, charts and access."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from html import unescape

from fastapi.testclient import TestClient

from genai_social.admin.app import create_app
from genai_social.admin.costs import Caps
from genai_social.admin.stats import (
    DAYS,
    AgentStat,
    DayPoint,
    Stats,
    criteria,
    line_chart,
)
from tests.test_admin_app import TOKEN, FakeSignaller, FakeStore
from tests.test_admin_costs import EMPTY, FakeCostStore

NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)
CAPS = Caps(Decimal("1.5"), Decimal(5), Decimal("0.9"))


def days(**kw: int) -> tuple[DayPoint, ...]:
    start = date(2026, 11, 27)
    return tuple(
        DayPoint(
            start + timedelta(days=n),
            kw.get("people", n),
            kw.get("human", 2 * n),
            kw.get("agent", n),
        )
        for n in range(DAYS)
    )


def crit(
    published: int = 9,
    rejected: int = 1,
    failed_runs_week: int = 0,
    median_reply_minutes: float | None = 12.0,
    month_spend_eur: Decimal = Decimal(10),
    now: datetime = NOW,
) -> tuple:  # type: ignore[type-arg]
    return criteria(
        published=published,
        rejected=rejected,
        failed_runs_week=failed_runs_week,
        median_reply_minutes=median_reply_minutes,
        month_spend_eur=month_spend_eur,
        now=now,
    )


def by_name(found: tuple) -> dict:  # type: ignore[type-arg]
    return {c.name: c for c in found}


def test_what_is_not_recorded_is_not_measured_never_met_or_zero() -> None:
    found = crit()
    unmeasured = [c for c in found if c.status == "not_measured"]
    names = {c.name for c in unmeasured}
    assert "Posts published on schedule" in names
    assert "Canon contradictions published" in names
    assert "Prompt tricks that changed a genial's behaviour" in names
    assert all(c.note for c in unmeasured)  # each says why
    # No value, except failed runs, whose "none recorded" is not proof of none.
    assert [c.name for c in unmeasured if c.value is not None] == [
        "Post runs that failed"
    ]


def test_the_measured_criteria_are_met_or_missed_against_their_targets() -> None:
    ok = by_name(crit())
    assert ok["Posts rejected at review"].status == "met"  # 10%
    assert ok["Post runs that failed"].status == "not_measured"  # no record, no proof
    assert ok["Post runs that failed"].value == "none recorded"
    assert ok["Median time to a genial's reply"].status == "met"
    assert ok["Spend"].status == "met"
    bad = by_name(
        crit(
            published=7,
            rejected=3,  # 30%
            failed_runs_week=2,
            median_reply_minutes=45.0,
            month_spend_eur=Decimal(150),  # day 10 of 31: the pace is about 64
        )
    )
    assert {n: c.status for n, c in bad.items() if c.status != "not_measured"} == {
        "Posts rejected at review": "missed",
        "Post runs that failed": "missed",
        "Median time to a genial's reply": "missed",
        "Spend": "missed",
    }
    assert bad["Posts rejected at review"].value == "30% (3 of 10)"


def test_without_decided_posts_or_replies_those_are_not_measured() -> None:
    found = by_name(crit(published=0, rejected=0, median_reply_minutes=None))
    assert found["Posts rejected at review"].status == "not_measured"
    assert found["Median time to a genial's reply"].status == "not_measured"


def test_the_spend_pace_follows_the_day_of_the_month() -> None:
    early = by_name(
        crit(month_spend_eur=Decimal(25), now=datetime(2026, 12, 3, tzinfo=UTC))
    )
    assert early["Spend"].status == "missed"  # day 3 of 31: the pace is about 19
    late = by_name(
        crit(month_spend_eur=Decimal(150), now=datetime(2026, 12, 31, tzinfo=UTC))
    )
    assert late["Spend"].status == "met"


def test_the_line_chart_has_a_point_a_day_for_each_of_the_three_lines() -> None:
    chart = line_chart(days())
    assert [line.name for line in chart.lines] == [
        "People active",
        "Comments by people",
        "Comments by genials",
    ]
    assert all(len(line.points.split()) == DAYS for line in chart.lines)
    assert chart.top == 2 * (DAYS - 1)  # the highest value
    assert len(chart.labels) == DAYS // 2
    quiet = line_chart(days(people=0, human=0, agent=0))
    assert quiet.top == 1  # never divides by zero


class FakeStats:
    def __init__(self, stats: Stats) -> None:
        self.result = stats

    async def stats(self, now: datetime) -> Stats:
        return self.result


def page(logged_in: bool = True, enabled: bool = True) -> tuple[Stats, object]:
    found = Stats(
        since=date(2026, 11, 27),
        days=days(),
        agents=(
            AgentStat("nova_chef", 5, 40, 12, 300),
            AgentStat("quiet_one", 0, 0, 0, 0),
        ),
        criteria=crit(),
    )
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        stats=FakeStats(found) if enabled else None,
        clock=lambda: NOW,
    )
    headers = {"Authorization": f"Bearer {TOKEN}"} if logged_in else {}
    return found, TestClient(app, follow_redirects=False).get("/stats", headers=headers)


def test_it_needs_the_token_and_exists_only_with_a_store() -> None:
    assert page(logged_in=False)[1].status_code == 303  # type: ignore[attr-defined]
    assert page(enabled=False)[1].status_code == 404  # type: ignore[attr-defined]


def test_the_page_shows_every_criterion_with_its_state_in_words() -> None:
    found, response = page()
    html = response.text  # type: ignore[attr-defined]
    assert response.status_code == 200  # type: ignore[attr-defined]
    for criterion in found.criteria:
        assert criterion.name in unescape(html)
    assert "Met" in html and "Not measured" in html  # words, never only a colour
    assert "Missed" not in html  # nothing missed in this example
    assert '<meta http-equiv="refresh" content="300">' in html
    assert 'href="/stats"' in html


def test_the_page_shows_the_activity_and_the_agents() -> None:
    html = page()[1].text  # type: ignore[attr-defined]
    assert html.count("<polyline") == 3
    assert "@nova_chef" in html and "@quiet_one" in html
    assert "300" in html and "<summary>The numbers</summary>" in html
