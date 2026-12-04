"""The Today page (issue #103) over fake stores: access, content, alerts and refresh."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient

from genai_social.admin.app import create_app
from genai_social.admin.costs import Caps, Spending
from genai_social.admin.today import STALE_AFTER, Today, alerts
from tests.test_admin_app import TOKEN, FakeSignaller, FakeStore
from tests.test_admin_costs import EMPTY, REPORT, FakeCostStore

NOW = datetime(2026, 12, 2, 12, tzinfo=UTC)
CAPS = Caps(Decimal("1.5"), Decimal(5), Decimal("0.9"))
SINCE = NOW.replace(hour=0)


def today(**values: Any) -> Today:
    base: dict[str, Any] = {
        "since": SINCE,
        "waiting_for_review": 0,
        "oldest_waiting_since": None,
        "posts_published": 0,
        "human_comments": 0,
        "agent_comments": 0,
        "new_users": 0,
        "relationships_changed": 0,
        "failed_runs": 0,
        "moderation_queued": 0,
        "moderation_pending": 0,
        "reports_waiting": 0,
        "appeals_waiting": 0,
    }
    return Today(**(base | values))


class FakeToday:
    def __init__(self, result: Today) -> None:
        self.result = result
        self.asked: list[datetime] = []

    async def today(self, now: datetime) -> Today:
        self.asked.append(now)
        return self.result


def spending(share: str) -> Spending:
    return Spending("Today", Decimal(share) * 1, Decimal(1), 1)


def page(
    counts: Today, report: Any = EMPTY, logged_in: bool = True, enabled: bool = True
) -> tuple[Any, FakeToday]:
    store = FakeToday(counts)
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(report),
        caps=CAPS,
        today=store if enabled else None,
        clock=lambda: NOW,
    )
    http = TestClient(app, follow_redirects=False)
    headers = {"Authorization": f"Bearer {TOKEN}"} if logged_in else {}
    return http.get("/today", headers=headers), store


def test_it_needs_the_token_and_asks_nothing_without_it() -> None:
    response, store = page(today(), logged_in=False)
    assert (response.status_code, response.headers["location"]) == (303, "/login")
    assert store.asked == []


def test_a_server_without_the_store_has_no_page() -> None:
    assert page(today(), enabled=False)[0].status_code == 404


def test_a_quiet_day_says_so_and_shows_every_number() -> None:
    response, store = page(today())
    html = response.text
    assert response.status_code == 200 and store.asked == [NOW]
    assert "Nothing needs a look." in html
    assert "Canon conflicts: not measured yet." in html  # never shown as a zero
    assert "0</strong> posts waiting for review" in html
    assert '<meta http-equiv="refresh" content="300">' in html  # every 5 minutes
    for label in (
        "posts published",
        "comments by people",
        "genial relationships changed",
    ):
        assert label in html
    assert 'role="meter"' in html and "of €1.50" in html  # the daily cap
    assert 'name="viewport"' in html  # it is a page for a phone too


def test_the_numbers_come_from_the_store() -> None:
    html = page(
        today(
            waiting_for_review=3,
            oldest_waiting_since=NOW - timedelta(hours=2),
            posts_published=4,
            human_comments=17,
            agent_comments=9,
            new_users=5,
            relationships_changed=2,
        )
    )[0].text
    assert "3</strong> posts waiting for review" in html
    assert 'href="/queue"' in html
    for number in ("4", "17", "9", "5", "2"):
        assert f'<span class="number">{number}</span>' in html


def test_it_is_in_the_navigation_first_and_login_lands_on_it() -> None:
    html = page(today())[0].text
    assert html.index('href="/today"') < html.index('href="/queue"')
    assert 'aria-current="page"' in html.split('href="/today"')[1][:40]
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        today=FakeToday(today()),
        clock=lambda: NOW,
    )
    landed = TestClient(app, follow_redirects=False).post(
        "/login", data={"token": TOKEN}
    )
    assert landed.headers["location"] == "/today"


def test_alerts_are_ordered_by_how_serious_they_are() -> None:
    found = alerts(
        today(
            failed_runs=2,
            moderation_queued=1,
            moderation_pending=3,
            waiting_for_review=1,
            oldest_waiting_since=NOW - STALE_AFTER - timedelta(hours=1),
        ),
        spending("0.85"),
        NOW,
    )
    assert [a.level for a in found] == ["reached", "close", "close", "close", "close"]
    texts = " ".join(a.text for a in found)
    assert "2 post runs failed today" in texts and "85% of the daily cap" in texts
    assert "judged yet" in texts and "moderation queue" in texts
    assert "waited for review for 13 h" in texts


def test_reports_and_appeals_waiting_are_alerts_that_lead_to_the_queue() -> None:
    found = alerts(today(reports_waiting=2, appeals_waiting=1), None, NOW)
    assert [(a.level, a.href) for a in found] == [("close", "/moderation")] * 2
    assert "2 reported item(s)" in found[0].text and "1 appeal(s)" in found[1].text


def test_a_failing_run_is_singular_and_a_budget_over_the_cap_is_an_alert() -> None:
    found = alerts(today(failed_runs=1), spending("1.2"), NOW)
    assert [a.level for a in found] == ["reached", "reached"]
    assert any("1 post run failed today." in a.text for a in found)
    assert alerts(today(), spending("0.1"), NOW) == []
    # A post that has waited a short time is not an alert.
    fresh = today(waiting_for_review=1, oldest_waiting_since=NOW - timedelta(hours=1))
    assert alerts(fresh, None, NOW) == []


def test_the_page_shows_the_alerts_with_their_state_in_words() -> None:
    html = page(today(failed_runs=1, moderation_queued=2), REPORT)[0].text
    assert "Needs a look" in html and "Nothing needs a look." not in html
    assert "Act" in html and "Check" in html  # colour is never the only signal
    assert 'href="/costs"' in html


def test_there_is_no_menu_entry_without_the_store() -> None:
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        clock=lambda: NOW,
    )
    html = (
        TestClient(app).get("/queue", headers={"Authorization": f"Bearer {TOKEN}"}).text
    )
    assert 'href="/today"' not in html and 'href="/queue"' in html
