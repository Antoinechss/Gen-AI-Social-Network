"""Map statuses on the Today page, over a fake review."""

from datetime import datetime
from typing import Any

from fastapi.testclient import TestClient

from genai_social.admin.app import create_app
from genai_social.admin.places import StatusChanged, WaitingStatus
from tests.test_admin_app import TOKEN, FakeSignaller, FakeStore
from tests.test_admin_costs import EMPTY, FakeCostStore
from tests.test_admin_today import CAPS, NOW, FakeToday, today

LINE = WaitingStatus(
    handle="livia",
    display_name="Livia",
    text='Chasing the "night" tram',
    version=3,
    written_at=NOW,
    pin="Lisbon, Portugal",
    story_place="a rooftop in Alfama",
    current="Unpacking.",
)


class FakePlaces:
    def __init__(self, *lines: WaitingStatus, changed: bool = False) -> None:
        self.lines = list(lines)
        self.changed = changed
        self.decided: list[tuple[str, int, str, bool]] = []

    async def waiting(self) -> list[WaitingStatus]:
        return self.lines

    async def decide(
        self, handle: str, version: int, text: str, approve: bool, now: datetime
    ) -> None:
        if self.changed:
            raise StatusChanged
        self.decided.append((handle, version, text, approve))


def client(places: FakePlaces) -> TestClient:
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        today=FakeToday(today()),
        places=places,
        clock=lambda: NOW,
    )
    return TestClient(app, follow_redirects=False)


AUTH = {"Authorization": f"Bearer {TOKEN}"}
FORM: dict[str, Any] = {"version": 3, "text": LINE.text, "decision": "approve"}


def test_today_shows_the_waiting_line_with_both_places() -> None:
    page = client(FakePlaces(LINE)).get("/today", headers=AUTH).text
    assert "Chasing the &#34;night&#34; tram" in page
    assert "pin: Lisbon, Portugal" in page
    assert "the story says: a rooftop in Alfama" in page
    assert "Unpacking." in page


def test_today_says_when_nothing_waits() -> None:
    page = client(FakePlaces()).get("/today", headers=AUTH).text
    assert "No line waits for approval." in page


def test_a_decision_needs_the_token() -> None:
    places = FakePlaces(LINE)
    assert client(places).post("/statuses/livia", data=FORM).status_code == 401
    assert places.decided == []


def test_a_decision_is_sent_once_and_redirects() -> None:
    places = FakePlaces(LINE)
    for decision in ("approve", "reject"):
        response = client(places).post(
            "/statuses/livia", headers=AUTH, data=FORM | {"decision": decision}
        )
        assert (response.status_code, response.headers["location"]) == (303, "/today")
    assert [approve for *_, approve in places.decided] == [True, False]


def test_a_line_that_changed_is_not_decided() -> None:
    response = client(FakePlaces(LINE, changed=True)).post(
        "/statuses/livia", headers=AUTH, data=FORM
    )
    assert response.status_code == 409
    assert "read the new one first" in response.text
