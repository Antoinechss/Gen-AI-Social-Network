"""The Spawner codes page, over a fake store, and how codes are made."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from genai_social.admin.app import create_app
from genai_social.admin.moderation import ModerationError, ReasonRequired
from genai_social.admin.spawner_codes import ALPHABET, Spawner, SpawnerCode, new_code
from tests.test_admin_app import TOKEN, FakeSignaller, FakeStore
from tests.test_admin_costs import EMPTY, FakeCostStore
from tests.test_admin_today import CAPS, NOW

UNUSED = SpawnerCode(
    uuid4(), "GNL-7KQ2-X9D4", "Paris <friend>", "unused", None, None, NOW
)
USED = SpawnerCode(uuid4(), "GNL-2222-3333", None, "redeemed", "sam", NOW, NOW)


class FakeSpawners:
    def __init__(self) -> None:
        self.asked: list[list[str | None]] = []
        self.revoked: list[UUID] = []
        self.actions: list[tuple[str, str, int, str]] = []

    async def codes(self) -> list[SpawnerCode]:
        return [UNUSED, USED]

    async def create(
        self, labels: Sequence[str | None], by: str, now: datetime
    ) -> list[SpawnerCode]:
        if len(labels) > 50:
            raise ReasonRequired("At most 50 codes at once.")
        self.asked.append(list(labels))
        return []

    async def revoke(self, code_id: UUID, by: str, now: datetime) -> None:
        self.revoked.append(code_id)

    async def spawners(self) -> list[Spawner]:
        return [Spawner("sam", "code", NOW, 1, 0, "GNL-2222-3333")]

    async def make_spawner(
        self, username: str, extra: int, reason: str, by: str
    ) -> None:
        if username == "ghost":
            raise ModerationError("No user with that username.")
        self.actions.append(("make", username, extra, reason))

    async def grant(self, username: str, extra: int, reason: str, by: str) -> None:
        self.actions.append(("grant", username, extra, reason))


def client(store: FakeSpawners) -> TestClient:
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        spawner_codes=store,
        clock=lambda: NOW,
    )
    return TestClient(app, follow_redirects=False)


AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_codes_are_readable_and_different() -> None:
    codes = {new_code() for _ in range(200)}
    assert len(codes) == 200
    for code in codes:
        prefix, left, right = code.split("-")
        assert (prefix, len(left), len(right)) == ("GNL", 4, 4)
        assert set(left + right) <= set(ALPHABET)


def test_the_page_lists_codes_and_spawners_and_escapes_labels() -> None:
    page = client(FakeSpawners()).get("/spawner-codes", headers=AUTH)
    assert page.status_code == 200
    assert "GNL-7KQ2-X9D4" in page.text and "Paris &lt;friend&gt;" in page.text
    assert "@sam" in page.text and "0 of 1" in page.text
    assert "Spawner codes" in page.text


def test_every_action_needs_the_admin() -> None:
    store = FakeSpawners()
    assert client(store).get("/spawner-codes").status_code == 303  # to the login
    assert client(store).post("/spawner-codes", data={"count": 3}).status_code == 401
    assert client(store).post(f"/spawner-codes/{UNUSED.id}/revoke").status_code == 401
    form = {"username": "sam", "reason": "x"}
    assert client(store).post("/spawners", data=form).status_code == 401
    assert store.asked == store.actions == store.revoked == []


def test_codes_are_made_by_number_or_by_label_and_revoked() -> None:
    store = FakeSpawners()
    made = client(store).post("/spawner-codes", headers=AUTH, data={"count": "3"})
    assert (made.status_code, made.headers["location"]) == (303, "/spawner-codes")
    client(store).post("/spawner-codes", headers=AUTH, data={"labels": "Ana\n\nBo"})
    assert store.asked == [[None, None, None], ["Ana", "Bo"]]
    client(store).post(f"/spawner-codes/{UNUSED.id}/revoke", headers=AUTH)
    assert store.revoked == [UNUSED.id]
    refused = client(store).post("/spawner-codes", headers=AUTH, data={"count": "99"})
    assert refused.status_code == 422 and "At most 50" in refused.text


def test_a_spawner_is_made_or_granted_with_a_reason() -> None:
    store = FakeSpawners()
    form = {"username": "sam", "extra": "5", "reason": "the owner"}
    assert client(store).post("/spawners", headers=AUTH, data=form).status_code == 303
    client(store).post("/spawners", headers=AUTH, data=form | {"grant": "1"})
    assert store.actions == [
        ("make", "sam", 5, "the owner"),
        ("grant", "sam", 5, "the owner"),
    ]
    ghost = client(store).post(
        "/spawners", headers=AUTH, data=form | {"username": "ghost"}
    )
    assert ghost.status_code == 422 and "No user with that username." in ghost.text
