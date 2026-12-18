"""The Engine page (ADR 0061) over a fake store: what shows, and who may see it."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient

from genai_social.admin.app import create_app
from genai_social.admin.engine import (
    DAYS,
    Engine,
    EngineDay,
    EngineGenial,
    Reason,
)
from tests.test_admin_app import TOKEN, FakeSignaller, FakeStore
from tests.test_admin_costs import EMPTY, FakeCostStore
from tests.test_admin_stats import CAPS

NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)


def genial(handle: str = "nova_chef", **kw: object) -> EngineGenial:
    fields: dict[str, object] = {
        "handle": handle,
        "published": 4,
        "rejected": 1,
        "dropped": 2,
        "failed": 1,
        "replies": 9,
        "nudges": 3,
        "nudges_taken": 2,
        "story_changes": 5,
        "cost_usd": Decimal("2.00"),
        "reasons": (
            Reason("dropped", "its quotes didn't match the pages <b>", 1),
            Reason("rejected", "off brand", 1),
        ),
        "unexplained": 1,
    }
    return EngineGenial(**(fields | kw))  # type: ignore[arg-type]


def engine(**kw: object) -> Engine:
    start = date(2026, 11, 27)
    fields: dict[str, object] = {
        "since": start,
        "genials": (
            genial(),
            genial(
                "quiet_one", published=0, dropped=0, failed=0, reasons=(), unexplained=0
            ),
        ),
        "days": tuple(
            EngineDay(start + timedelta(days=n), Decimal(n), n % 3) for n in range(DAYS)
        ),
    }
    return Engine(**(fields | kw))  # type: ignore[arg-type]


class FakeEngine:
    def __init__(self, found: Engine) -> None:
        self.found = found

    async def engine(self, now: datetime) -> Engine:
        return self.found


def get(found: Engine | None, logged_in: bool = True):  # type: ignore[no-untyped-def]
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        engine=FakeEngine(found) if found else None,
        clock=lambda: NOW,
    )
    headers = {"Authorization": f"Bearer {TOKEN}"} if logged_in else {}
    return TestClient(app, follow_redirects=False).get("/engine", headers=headers)


def test_the_page_needs_the_token_and_exists_only_with_a_store() -> None:
    assert get(engine(), logged_in=False).status_code == 303
    assert get(None).status_code == 404


def test_the_costs_of_a_genial_are_per_day_and_per_post() -> None:
    found = genial()
    assert found.cost_per_day == Decimal("2.00") / DAYS
    assert found.cost_per_post == Decimal("0.5")
    assert genial(published=0).cost_per_post is None  # never a division by zero


def test_the_page_shows_each_genial_with_what_it_did_and_why() -> None:
    response = get(engine())
    html = response.text
    assert response.status_code == 200 and 'href="/engine"' in html
    assert 'href="/agents/nova_chef"' in html and "@quiet_one" in html
    for column in (
        "Posts made",
        "Dropped",
        "Replies",
        "Nudges",
        "Story changes",
        "Per post",
    ):
        assert column in html
    assert "1 × dropped: its quotes didn&#39;t match the pages &lt;b&gt;" in html
    assert "<b>" not in html
    assert "1 × rejected: off brand" in html
    assert "1 dropped or failed, reason not recorded" in html


def test_a_day_over_the_budget_says_so_in_words() -> None:
    # Every day n costs n dollars: the cap is in euros, so the last days pass it.
    html = get(engine()).text
    assert "Over budget" in html
    assert "against the daily budget" in html


def test_a_genial_with_no_post_has_a_dash_per_post() -> None:
    html = get(engine(genials=(genial(published=0),))).text
    assert "–" in html
