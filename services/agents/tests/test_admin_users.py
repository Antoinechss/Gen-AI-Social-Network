"""The Users pages (ADR 0061) over a fake store: what shows, and who may see it."""

from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from genai_social.admin.app import create_app
from genai_social.admin.users import (
    OwnedGenial,
    UserComment,
    UserDetail,
    UserLine,
    UserNudge,
)
from tests.test_admin_app import TOKEN, FakeSignaller, FakeStore
from tests.test_admin_costs import EMPTY, FakeCostStore
from tests.test_admin_stats import CAPS

NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)


def line(username: str = "jade", **kw: object) -> UserLine:
    fields: dict[str, object] = {
        "username": username,
        "email": f"{username}@example.com",
        "via": "email",
        "created_at": NOW,
        "confirmed": True,
        "existing": False,
        "last_seen": NOW,
        "comments": 3,
        "likes": 5,
        "nudges": 1,
        "genials": 1,
        "reports": 0,
        "sparks": 7,
    }
    return UserLine(**(fields | kw))  # type: ignore[arg-type]


class FakeUsers:
    def __init__(self) -> None:
        self.asked: list[str] = []
        self.rows = [line("jade"), line("sam", confirmed=False, last_seen=None)]

    async def users(self, query: str) -> Sequence[UserLine]:
        self.asked.append(query)
        return [r for r in self.rows if query in r.username] if query else self.rows

    async def user(self, username: str) -> UserDetail | None:
        found = [r for r in self.rows if r.username == username]
        if not found:
            return None
        return UserDetail(
            line=found[0],
            genials=[OwnedGenial("nova_chef", "active", False, NOW)],
            comments=[UserComment("so good <b>x</b>", uuid4(), NOW, False)],
            nudges=[UserNudge("nova_chef", "try pasta", NOW, None)],
            reports=[],
            sparks_lines=[],
            opens=4,
        )


def get(path: str, users: FakeUsers | None, logged_in: bool = True):  # type: ignore[no-untyped-def]
    app = create_app(
        token=TOKEN,
        store=FakeStore(),
        signaller=FakeSignaller(),
        costs=FakeCostStore(EMPTY),
        caps=CAPS,
        users=users,
        clock=lambda: NOW,
    )
    headers = {"Authorization": f"Bearer {TOKEN}"} if logged_in else {}
    return TestClient(app, follow_redirects=False).get(path, headers=headers)


def test_the_pages_need_the_token_and_exist_only_with_a_store() -> None:
    assert get("/users", FakeUsers(), logged_in=False).status_code == 303
    assert get("/users/jade", FakeUsers(), logged_in=False).status_code == 303
    assert get("/users", None).status_code == 404
    assert get("/users/jade", None).status_code == 404


def test_the_list_shows_each_user_with_the_asked_columns() -> None:
    response = get("/users", FakeUsers())
    html = response.text
    assert response.status_code == 200 and 'href="/users"' in html
    assert "@jade" in html and "jade@example.com" in html and "2026-12-10 12:00" in html
    assert "Confirmed" in html and "Not yet" in html  # words, never only a colour
    assert "never" in html  # sam has no last seen
    for column in ("Comments", "Likes", "Nudges", "Genials", "Reports made", "Sparks"):
        assert column in html


def test_a_search_is_passed_on_and_an_empty_result_says_so() -> None:
    users = FakeUsers()
    html = get("/users?q=ja", users).text
    assert users.asked == ["ja"] and "@jade" in html and "@sam" not in html
    assert "Nobody matches" in get("/users?q=zzz", users).text


def test_an_account_from_before_confirmation_is_reminded_not_flagged_as_missing() -> (
    None
):
    users = FakeUsers()
    users.rows = [line("old", confirmed=False, existing=True)]
    html = get("/users", users).text
    assert "Reminded only" in html and "Not yet" not in html


def test_a_user_page_shows_their_genials_nudges_and_comments_escaped() -> None:
    response = get("/users/jade", FakeUsers())
    html = response.text
    assert response.status_code == 200
    assert 'href="/agents/nova_chef"' in html and "try pasta" in html
    assert "4 app opens" in html
    assert "so good &lt;b&gt;x&lt;/b&gt;" in html and "<b>x</b>" not in html


def test_an_unknown_user_is_a_404() -> None:
    assert get("/users/nobody", FakeUsers()).status_code == 404
