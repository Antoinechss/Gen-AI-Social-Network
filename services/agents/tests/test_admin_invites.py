"""The Invites page, over a fake store, and how codes are made."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from genai_social.admin.app import create_app
from genai_social.admin.invites import ALPHABET, Invite, NewCode, code_hash, new_code
from genai_social.admin.moderation import ReasonRequired
from tests.test_admin_app import TOKEN, FakeSignaller, FakeStore
from tests.test_admin_costs import EMPTY, FakeCostStore
from tests.test_admin_today import CAPS, NOW

OLD = Invite(uuid4(), "X9D4", "Paris <friend>", "unused", NOW, None, None, NOW)


class FakeInvites:
    def __init__(self) -> None:
        self.asked: list[list[str]] = []
        self.revoked: list[UUID] = []

    async def invites(self, now: datetime) -> list[Invite]:
        return [OLD]

    async def create(
        self, labels: Sequence[str], by: str, now: datetime
    ) -> list[NewCode]:
        if not any(labels):
            raise ReasonRequired("Write a label, one line for each code.")
        self.asked.append(list(labels))
        return [NewCode(label, "7KQ2M-X9D4R") for label in labels]

    async def revoke(self, invite_id: UUID, by: str, now: datetime) -> None:
        self.revoked.append(invite_id)


def client(store: FakeInvites) -> TestClient:
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        invites=store,
        clock=lambda: NOW,
    )
    return TestClient(app, follow_redirects=False)


AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_a_code_is_hashed_as_the_api_does() -> None:
    # The same vector as services/api's tests/test_invites.py.
    assert code_hash("7kq2m-x9d4r").hex() == (
        "0a2009d2bc75ef2638b0f69afa46cb6d69fa98a109f5c481af79deda367e1344"
    )


def test_codes_are_readable_and_different() -> None:
    codes = {new_code() for _ in range(200)}
    assert len(codes) == 200
    for code in codes:
        left, right = code.split("-")
        assert len(left) == len(right) == 5
        assert set(left + right) <= set(ALPHABET)


def test_new_codes_are_shown_on_the_page_that_made_them() -> None:
    store = FakeInvites()
    page = client(store).post("/invites", headers=AUTH, data={"labels": "Ana\nBo"})
    assert page.status_code == 200
    assert page.text.count("7KQ2M-X9D4R") == 2
    assert "7KQ2M-X9D4R" not in client(store).get("/invites", headers=AUTH).text


def test_the_list_shows_text_as_text_and_needs_the_token() -> None:
    store = FakeInvites()
    assert "Paris &lt;friend&gt;" in client(store).get("/invites", headers=AUTH).text
    assert client(store).post("/invites", data={"labels": "x"}).status_code == 401
    assert client(store).post(f"/invites/{OLD.id}/revoke").status_code == 401
    assert (store.asked, store.revoked) == ([], [])


def test_revoking_redirects_and_an_empty_form_says_why() -> None:
    store = FakeInvites()
    done = client(store).post(f"/invites/{OLD.id}/revoke", headers=AUTH)
    assert (done.status_code, done.headers["location"]) == (303, "/invites")
    assert store.revoked == [OLD.id]
    refused = client(store).post("/invites", headers=AUTH, data={"labels": ""})
    assert refused.status_code == 422
