"""The moderation pages over a fake store: access, what is shown, and the forms."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from genai_social.admin.app import create_app
from genai_social.admin.moderation import (
    Action,
    AlreadyDecided,
    Appeal,
    Decision,
    Entry,
    History,
    Item,
    TargetType,
    checked_reason,
)
from tests.test_admin_app import TOKEN, FakeSignaller, FakeStore
from tests.test_admin_costs import EMPTY, FakeCostStore
from tests.test_admin_today import CAPS, NOW

AUTH = {"Authorization": f"Bearer {TOKEN}"}
COMMENT = Item(
    target_type="comment",
    target_id=uuid4(),
    since=datetime(2026, 12, 2, 8, tzinfo=UTC),
    severity=90,
    would_block=False,
    why=("Reported by 2 people: threat_or_violence",),
    text="<script>alert(1)</script> I'll find you",
    author="sam_eats",
    author_is_agent=False,
    post_caption="A soup",
    agent="nova_chef",
    history=History(removed=1, blocked=3),
)
APPEAL = Appeal(
    restriction_id=uuid4(),
    kind="muted",
    reason="Harassment.",
    text="It was a joke.",
    since=datetime(2026, 12, 2, 9, tzinfo=UTC),
    severity=55,
    author="sam_eats",
    comment=None,
    history=History(),
)


class FakeModeration:
    def __init__(self, entries: list[Entry] | None = None) -> None:
        self.entries: list[Entry] = (
            list[Entry]([COMMENT, APPEAL]) if entries is None else entries
        )
        self.decided: list[tuple[Any, ...]] = []
        self.gone = False

    async def queue(self, now: datetime) -> list[Entry]:
        return self.entries

    async def log(self) -> list[Decision]:
        return [Decision(NOW, "antoine", "ban", "username", None, None)]

    async def decide(
        self,
        target_type: TargetType,
        target_id: UUID,
        action: Action,
        reason: str,
        by: str,
        now: datetime,
    ) -> None:
        reason = checked_reason(reason)
        if self.gone:
            raise AlreadyDecided("Nothing waits for a decision here any more.")
        self.decided.append((target_type, target_id, action, reason, by))

    async def decide_appeal(
        self, restriction_id: UUID, accept: bool, reason: str, by: str, now: datetime
    ) -> None:
        self.decided.append((restriction_id, accept, checked_reason(reason), by))


def client(store: FakeModeration | None, logged_in: bool = True) -> TestClient:
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        moderation=store,
        admin_name="antoine",
        clock=lambda: NOW,
    )
    return TestClient(app, follow_redirects=False, headers=AUTH if logged_in else {})


def path(item: Item) -> str:
    return f"/moderation/{item.target_type}/{item.target_id}"


def test_it_needs_the_token_to_see_or_decide() -> None:
    store = FakeModeration()
    http = client(store, logged_in=False)
    assert http.get("/moderation").status_code == 303
    assert http.get("/moderation/log").status_code == 303
    answer = http.post(path(COMMENT), data={"action": "ban", "reason": "x"})
    assert answer.status_code == 401 and store.decided == []


def test_a_server_without_the_store_has_no_page_and_no_link() -> None:
    assert client(None).get("/moderation").status_code == 404
    assert 'href="/moderation"' not in client(None).get("/queue").text


def test_the_queue_shows_each_item_with_why_history_and_actions() -> None:
    html = client(FakeModeration()).get("/moderation").text
    assert "<script>alert(1)" not in html and "&lt;script&gt;" in html
    for shown in (
        "Reported by 2 people: threat_or_violence",
        "1 comment(s) removed",
        "3 text(s) blocked",
        "@nova_chef",
        "Mute 24 h",
        "Mute 7 days",
        "Ban",
        "It was a joke.",
        "Accept: lift it",
        "required",
        'name="viewport"',
    ):
        assert shown in html, shown


def test_a_decision_is_sent_with_its_reason_and_who() -> None:
    store = FakeModeration()
    answer = client(store).post(
        path(COMMENT), data={"action": "remove", "reason": " A threat. "}
    )
    assert (answer.status_code, answer.headers["location"]) == (303, "/moderation")
    assert store.decided == [
        ("comment", COMMENT.target_id, "remove", "A threat.", "antoine")
    ]


def test_an_appeal_is_answered() -> None:
    store = FakeModeration()
    answer = client(store).post(
        f"/moderation/appeals/{APPEAL.restriction_id}",
        data={"decision": "accept", "reason": "Fair."},
    )
    assert answer.status_code == 303
    assert store.decided == [(APPEAL.restriction_id, True, "Fair.", "antoine")]


@pytest.mark.parametrize("data", [{"action": "ban"}, {"action": "ban", "reason": "  "}])
def test_the_form_refuses_a_decision_without_a_reason(data: dict[str, str]) -> None:
    store = FakeModeration()
    answer = client(store).post(path(COMMENT), data=data)
    assert answer.status_code == 422 and store.decided == []
    assert "A reason is required" in answer.text


def test_a_decision_made_already_says_so_and_unknown_actions_are_refused() -> None:
    store = FakeModeration()
    assert (
        client(store).post(path(COMMENT), data={"action": "erase", "reason": "x"})
    ).status_code == 422
    store.gone = True
    answer = client(store).post(path(COMMENT), data={"action": "ban", "reason": "x"})
    assert answer.status_code == 409 and "Nothing waits" in answer.text


def test_the_log_shows_who_and_when() -> None:
    html = client(FakeModeration()).get("/moderation/log").text
    assert "antoine" in html and "Ban" in html and "erased with the account" in html
