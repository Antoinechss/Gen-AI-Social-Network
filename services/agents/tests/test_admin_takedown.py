"""Taking posts down from the admin pages, over fakes."""

from collections.abc import Sequence
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from genai_social.admin.app import create_app
from genai_social.admin.moderation import History as Past
from genai_social.admin.moderation import Item, NotAllowed, checked_reason
from genai_social.admin.store import Decision
from genai_social.admin.takedown import Cleanup
from tests.test_admin_app import TOKEN, FakeSignaller, FakeStore
from tests.test_admin_costs import EMPTY, FakeCostStore
from tests.test_admin_moderation import FakeModeration
from tests.test_admin_today import CAPS, NOW

AUTH = {"Authorization": f"Bearer {TOKEN}"}
POST = uuid4()
PUBLISHED = Decision(POST, "nova_chef", "A soup", "approved", None, NOW)
REPORTED = Item(
    target_type="post",
    target_id=POST,
    since=NOW,
    severity=20,
    would_block=False,
    why=("Reported by 1 person: other",),
    text="A soup",
    author="nova_chef",
    author_is_agent=True,
    post_caption=None,
    agent="nova_chef",
    history=Past(),
)


class History(FakeStore):
    def __init__(self, decision: Decision = PUBLISHED) -> None:
        super().__init__()
        self.decision = decision

    async def history(self, limit: int = 50) -> Sequence[Decision]:
        return [self.decision]


class FakeTakedowns:
    def __init__(self, cleanup: Cleanup | None = None) -> None:
        self.cleanup = cleanup or Cleanup(files_removed=True, memory_updated=True)
        self.taken: list[tuple[UUID, str, str]] = []
        self.refuse = False

    async def take_down(self, post_id: UUID, reason: str, by: str) -> Cleanup:
        reason = checked_reason(reason)
        if self.refuse:
            raise NotAllowed("This post isn't published.")
        self.taken.append((post_id, reason, by))
        return self.cleanup

    async def statuses(self, post_ids: Sequence[UUID]) -> dict[UUID, Cleanup]:
        done = {post for post, _, _ in self.taken}
        return {post: self.cleanup for post in post_ids if post in done}


def client(service: FakeTakedowns | None, logged_in: bool = True) -> TestClient:
    app = create_app(
        token=TOKEN,
        store=History(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        moderation=FakeModeration([REPORTED]),
        takedowns=service,
        admin_name="antoine",
        clock=lambda: NOW,
    )
    return TestClient(app, headers=AUTH if logged_in else {}, follow_redirects=False)


def test_a_published_post_is_taken_down_from_the_history() -> None:
    service = FakeTakedowns()
    http = client(service)
    assert f'action="/posts/{POST}/takedown"' in http.get("/history").text
    answer = http.post(f"/posts/{POST}/takedown", data={"reason": " Spam. "})
    assert (answer.status_code, answer.headers["location"]) == (303, "/history")
    assert service.taken == [(POST, "Spam.", "antoine")]
    after = http.get("/history").text
    assert "Taken down" in after
    assert "Clean-up not finished" not in after


def test_an_unfinished_clean_up_is_shown_with_a_retry() -> None:
    service = FakeTakedowns(Cleanup(files_removed=False, memory_updated=True))
    http = client(service)
    answer = http.post(
        f"/moderation/post/{POST}", data={"action": "remove", "reason": "Spam."}
    )
    assert answer.headers["location"] == "/history"
    html = http.get("/history").text
    assert "Clean-up not finished: public files" in html
    assert "Retry" in html


def test_a_reported_post_offers_a_takedown() -> None:
    service = FakeTakedowns()
    http = client(service)
    assert ">Take down</button>" in http.get("/moderation").text
    answer = http.post(
        f"/moderation/post/{POST}", data={"action": "remove", "reason": "Spam."}
    )
    assert answer.headers["location"] == "/moderation"
    assert service.taken == [(POST, "Spam.", "antoine")]


def test_a_reason_is_required_and_a_refusal_is_shown() -> None:
    service = FakeTakedowns()
    http = client(service)
    assert http.post(f"/posts/{POST}/takedown", data={"reason": " "}).status_code == 422
    service.refuse = True
    refused = http.post(f"/posts/{POST}/takedown", data={"reason": "Spam."})
    assert refused.status_code == 409
    assert "isn&#39;t published" in refused.text
    assert service.taken == []


def test_taking_down_needs_the_token_and_the_service() -> None:
    service = FakeTakedowns()
    anonymous = client(service, logged_in=False)
    answer = anonymous.post(f"/posts/{POST}/takedown", data={"reason": "Spam."})
    assert answer.status_code == 401
    assert service.taken == []
    without = client(None)
    assert (
        without.post(f"/posts/{POST}/takedown", data={"reason": "x"}).status_code == 404
    )
    assert "/takedown" not in without.get("/history").text
