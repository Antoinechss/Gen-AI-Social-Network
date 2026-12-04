"""The Suggestions page, over a fake store."""

from datetime import datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from genai_social.admin.app import create_app
from genai_social.admin.moderation import ReasonRequired
from genai_social.admin.suggestions import Idea, SuggestionAction
from tests.test_admin_app import TOKEN, FakeSignaller, FakeStore
from tests.test_admin_costs import EMPTY, FakeCostStore
from tests.test_admin_today import CAPS, NOW

IDEA = Idea(
    id=uuid4(),
    name="Sol <script>",
    concept="A lighthouse keeper who bakes bread for sailors.",
    niche="coast",
    city="Porto",
    author="sam",
    status="in_review",
    votes=0,
    categories=("brand",),
    reports=("impersonation: “looks like someone”",),
    created_at=NOW,
    genial=None,
    rejection_reason=None,
)


class FakeSuggestions:
    def __init__(self, *ideas: Idea, refuse: bool = False) -> None:
        self.found = list(ideas)
        self.refuse = refuse
        self.decided: list[tuple[str, str, str, int]] = []

    async def ideas(self) -> list[Idea]:
        return self.found

    async def genials(self) -> list[str]:
        return ["livia"]

    async def decide(
        self,
        suggestion_id: UUID,
        action: SuggestionAction,
        reason: str,
        handle: str,
        checked: int,
        by: str,
        now: datetime,
    ) -> None:
        if self.refuse:
            raise ReasonRequired("A rejection needs a reason: its author reads it.")
        self.decided.append((action, reason, handle, checked))


def client(store: FakeSuggestions) -> TestClient:
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        suggestions=store,
        clock=lambda: NOW,
    )
    return TestClient(app, follow_redirects=False)


AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_the_page_shows_what_was_typed_as_text() -> None:
    page = client(FakeSuggestions(IDEA)).get("/suggestions", headers=AUTH).text
    assert "Sol &lt;script&gt;" in page
    assert "brand" in page
    assert "looks like someone" in page
    assert "Clearly an adult" in page
    assert "Mark as spawned" not in page


def test_decisions_need_the_token() -> None:
    store = FakeSuggestions(IDEA)
    response = client(store).post(f"/suggestions/{IDEA.id}", data={"action": "list"})
    assert response.status_code == 401
    assert store.decided == []


def test_an_approval_sends_the_ticked_checklist() -> None:
    store = FakeSuggestions(IDEA)
    response = client(store).post(
        f"/suggestions/{IDEA.id}",
        headers=AUTH,
        data={"action": "approve", "checked": ["1", "2", "3"]},
    )
    assert (response.status_code, response.headers["location"]) == (303, "/suggestions")
    assert store.decided == [("approve", "", "", 3)]


def test_a_refused_decision_says_why() -> None:
    response = client(FakeSuggestions(IDEA, refuse=True)).post(
        f"/suggestions/{IDEA.id}", headers=AUTH, data={"action": "reject"}
    )
    assert response.status_code == 422
    assert "needs a reason" in response.text
