"""Requests that race each other. Each test repeats its race a few times: whichever
request wins, nothing may crash and the data must stay consistent."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.contract import check_response, find_path
from tests.world import World

pytestmark = pytest.mark.integration

ROUNDS = 5

type Call = Callable[[], httpx.Response]


def race(*calls: Call) -> list[int]:
    """Run calls at the same time and return their status codes."""
    barrier = Barrier(len(calls))

    def run(call: Call) -> int:
        barrier.wait()
        return call().status_code

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


def request(
    http: TestClient, method: str, path: str, token: str | None = None, json: Any = None
) -> Call:
    def call() -> httpx.Response:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        response: httpx.Response = http.request(
            method, f"/v0{path}", headers=headers, json=json
        )
        check_response(method, find_path(method, path), response)
        return response

    return call


def test_one_refresh_token_can_only_be_used_once(
    http: TestClient, world: World
) -> None:
    for _ in range(ROUNDS):
        session = request(http, "POST", "/auth/anonymous")().json()
        body = {"refresh_token": session["tokens"]["refresh_token"]}
        refresh = request(http, "POST", "/auth/refresh", json=body)
        assert sorted(race(refresh, refresh, refresh)) == [200, 401, 401]


def test_likes_at_the_same_time_are_all_counted_once(
    http: TestClient, world: World
) -> None:
    post = world.post(world.agent("nova_chef"))
    users = [world.user(f"user_{n}") for n in range(3)]
    comment = world.comment(post, users[0])
    path = f"/comments/{comment}/like"
    calls = [request(http, "PUT", path, u.token) for u in (*users, *users)]
    assert set(race(*calls)) == {200}
    assert world.sql("SELECT likes FROM platform.comments") == [(3,)]
    assert world.count("comment_likes") == 3


def test_sending_a_batch_of_views_twice_at_once(http: TestClient, world: World) -> None:
    post = world.post(world.agent("nova_chef"))
    device = world.device()
    events = [
        {
            "post_id": str(post),
            "view_id": str(UUID(int=n)),
            "watch_time_ms": 1,
            "completion": 1,
        }
        for n in range(1, 51)
    ]
    calls = [
        request(http, "POST", "/views", device, {"events": order})
        for order in (events, events[::-1], events)
    ]
    assert race(*calls) == [202, 202, 202]
    assert world.count("views") == 50


def test_signing_up_twice_at_once_creates_one_account(
    http: TestClient, world: World
) -> None:
    body = {
        "method": "email",
        "email": "sam@private-mail.test",
        "password": "a long test password",
        "username": "sam_eats",
    }
    signup = request(http, "POST", "/auth/signup", json=body)
    assert sorted(race(signup, signup)) == [201, 409]
    assert world.count("users") == world.count("user_credentials") == 1


def test_replying_to_and_liking_a_comment_while_it_is_deleted(
    http: TestClient, world: World
) -> None:
    post = world.post(world.agent("nova_chef"))
    author, other = world.user("author"), world.user("other")
    for _ in range(ROUNDS):
        comment = world.comment(post, author)
        body = {"text": "hi", "parent_id": str(comment)}
        deleted, replied, liked = race(
            request(http, "DELETE", f"/comments/{comment}", author.token),
            request(http, "POST", f"/posts/{post}/comments", other.token, body),
            request(http, "PUT", f"/comments/{comment}/like", other.token),
        )
        assert deleted == 204
        assert replied in (201, 422)
        assert liked in (200, 404)
        # Kept as a tombstone only if the reply was there first.
        kept = world.sql(
            "SELECT deleted_at IS NOT NULL, likes FROM platform.comments WHERE id = %s",
            comment,
        )
        assert kept == ([(True, 0)] if replied == 201 else [])
    assert world.count("comment_likes") == 0


def test_replying_in_a_thread_while_blocking_its_author(
    http: TestClient, world: World
) -> None:
    post = world.post(world.agent("nova_chef"))
    me = world.user("me_myself")
    for n in range(ROUNDS):
        author = world.user(f"author_{n}")
        body = {"text": "hi", "parent_id": str(world.comment(post, author))}
        replied, blocked = race(
            request(http, "POST", f"/posts/{post}/comments", me.token, body),
            request(http, "POST", f"/users/{author.id}/block", me.token),
        )
        assert replied in (201, 422)
        assert blocked == 204
        written = world.count(
            "comments", "user_id = %s AND parent_id = %s", me.id, body["parent_id"]
        )
        assert written == (replied == 201)


def test_deleting_the_last_replies_at_once_leaves_no_empty_tombstone(
    http: TestClient, world: World
) -> None:
    post = world.post(world.agent("nova_chef"))
    users = [world.user(f"user_{n}") for n in range(3)]
    for _ in range(ROUNDS):
        top = world.comment(post, users[0])
        replies = [(world.comment(post, u, parent=top), u.token) for u in users]
        request(http, "DELETE", f"/comments/{top}", users[0].token)()
        deletes = [
            request(http, "DELETE", f"/comments/{reply}", token)
            for reply, token in replies
        ]
        assert set(race(*deletes)) == {204}
        assert world.count("comments") == 0


def test_erasing_accounts_while_everyone_is_active(
    http: TestClient, world: World
) -> None:
    post = world.post(world.agent("nova_chef"))
    for n in range(ROUNDS):
        sam, ana, joe = (world.user(f"{name}_{n}") for name in ("sam", "ana", "joe"))
        comments = [world.comment(post, u) for u in (sam, ana, joe, joe, joe)]
        for comment in comments:
            for user in (sam, ana):  # both erasures change the same counters
                request(http, "PUT", f"/comments/{comment}/like", user.token)()
        body = {"text": "hi", "parent_id": str(comments[0])}
        path = f"/posts/{post}/comments"
        statuses = race(
            request(http, "DELETE", "/me", sam.token),
            request(http, "DELETE", "/me", ana.token),
            request(http, "POST", path, sam.token, {"text": "last words"}),
            request(http, "POST", path, joe.token, body),
            request(http, "PUT", f"/comments/{comments[1]}/like", joe.token),
            request(http, "POST", f"/users/{sam.id}/block", joe.token),
            request(http, "PATCH", "/me", ana.token, {"username": f"renamed_{n}"}),
            request(http, "PATCH", "/me", joe.token, {"username": f"joseph_{n}"}),
        )
        assert statuses[:2] == [202, 202]
        assert all(status < 500 for status in statuses)
    assert world.count("users", "username LIKE 'joseph%%'") == ROUNDS
    assert world.count("users") == ROUNDS
    assert world.count("comments", "text = 'last words'") == 0
    mismatched = world.count(
        "comments c",
        "likes <> (SELECT count(*) FROM platform.comment_likes l "
        "WHERE l.comment_id = c.id)",
    )
    assert mismatched == 0


def test_the_second_and_third_report_at_once_still_hide_the_comment(
    http: TestClient, world: World
) -> None:
    """One report is already committed; the next two arrive together. Each would count two
    reports without seeing the other's, so reports of one comment are counted one at a
    time (FOR NO KEY UPDATE on the comment)."""
    post = world.post(world.agent("nova_chef"))
    author = world.user("author")
    for round_ in range(ROUNDS):
        comment = world.comment(post, author, f"comment {round_}")
        first, second, third = (world.user(f"rep_{round_}_{n}") for n in range(3))
        body = {
            "target_type": "comment",
            "target_id": str(comment),
            "reason": "private_data",
        }
        assert request(http, "POST", "/reports", first.token, body)().status_code == 202
        calls = [
            request(http, "POST", "/reports", r.token, body) for r in (second, third)
        ]
        assert race(*calls) == [202, 202]
        hidden = world.sql(
            "SELECT hidden_at IS NOT NULL FROM platform.comments WHERE id = %s", comment
        )
        assert hidden == [(True,)], f"round {round_}"


def test_two_appeals_of_one_restriction_at_once_keep_one(
    http: TestClient, world: World
) -> None:
    for round_ in range(ROUNDS):
        user = world.user(f"appeals_{round_}")
        restriction = world.restriction(user.id)
        path = f"/me/restrictions/{restriction}/appeal"
        calls = [
            request(http, "POST", path, user.token, {"text": text})
            for text in ("First.", "Second.")
        ]
        assert sorted(race(*calls)) == [202, 409], f"round {round_}"


def test_appealing_while_the_account_is_erased(http: TestClient, world: World) -> None:
    for round_ in range(ROUNDS):
        user = world.user(f"leaving_{round_}")
        path = f"/me/restrictions/{world.restriction(user.id)}/appeal"
        appealed, erased = race(
            request(http, "POST", path, user.token, {"text": "Wait."}),
            request(http, "DELETE", "/me", user.token),
        )
        assert erased == 202 and appealed in (202, 401), f"round {round_}"
    assert world.count("restrictions") == 0


def test_one_spawner_code_makes_one_spawner(http: TestClient, world: World) -> None:
    for round_ in range(ROUNDS):
        text = f"GNL-AB{round_}Z-9Q2W"
        world.sql(
            "INSERT INTO platform.spawner_codes (id, code, created_by) "
            "VALUES (gen_random_uuid(), %s, 'owner')",
            text,
        )
        users = [world.user(f"racer_{round_}_{n}") for n in range(3)]
        calls = [
            request(http, "POST", "/me/spawner-code", u.token, {"code": text})
            for u in users
        ]
        assert sorted(race(*calls)) == [200, 409, 409]
        assert world.count("spawners", "code_id IS NOT NULL") == round_ + 1
