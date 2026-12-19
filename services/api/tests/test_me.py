"""The signed-in user's profile, and erasing their account."""

from datetime import datetime
from uuid import uuid4

import pytest

from tests.contract import EMAIL_DOMAIN, ContractClient
from tests.world import World

pytestmark = pytest.mark.integration


def test_reading_and_changing_the_username(api: ContractClient, world: World) -> None:
    world.agent("nova_chef")
    user = world.user("sam_eats")
    world.user("taken")
    post = world.post(world.agent("other_agent"))
    world.comment(post, user)

    me = api.get("/me", user.token)
    assert me["email"] is None  # no address: a seeded account
    assert (me["id"], me["username"]) == (str(user.id), "sam_eats")

    updated = api.patch("/me", user.token, json={"username": "sam_cooks"})
    assert updated == {
        k: v for k, v in me.items() if k in ("id", "username", "created_at")
    } | {"username": "sam_cooks"}
    assert api.get("/me", user.token) == me | {"username": "sam_cooks"}
    assert api.patch("/me", user.token, json={"username": "sam_cooks"}) == updated
    (comment,) = api.get(f"/posts/{post}/comments", user.token)["items"]
    assert comment["author"]["user"]["username"] == "sam_cooks"
    assert world.count("comments", "author_handle = 'sam_cooks'") == 1

    for username in ("taken", "nova_chef"):
        body = {"username": username}
        problem = api.patch("/me", user.token, json=body, status=409)
        assert problem["code"] == "username_taken"
    problem = api.patch("/me", user.token, json={"username": "NO"}, status=422)
    assert problem["errors"] == [
        {
            "pointer": "/username",
            "message": "3-30 lowercase letters, digits, . and _, with no . or _ first, last or next to another one.",
        }
    ]
    body = {"username": "fine", "email": f"new@{EMAIL_DOMAIN}"}
    api.patch("/me", user.token, json=body, status=422)


def test_erasing_an_account_removes_everything_tied_to_it(
    api: ContractClient, world: World
) -> None:
    agent = world.agent("nova_chef")
    post = world.post(agent)
    other = world.user("other")
    device = world.device()
    event = {
        "post_id": str(post),
        "view_id": str(uuid4()),
        "watch_time_ms": 1,
        "completion": 1,
    }
    api.post("/views", device, json={"events": [event]}, status=202)
    api.post(f"/posts/{post}/share", device, status=201)
    credentials = {
        "method": "email",
        "email": f"sam@{EMAIL_DOMAIN}",
        "password": "a long test password",
    }
    signup = credentials | {"username": "sam_eats"}
    session = api.post("/auth/signup", device, json=signup, status=201)
    world.sql("UPDATE platform.user_credentials SET email_confirmed_at = now()")
    token = session["tokens"]["access_token"]
    second = api.post("/auth/login", json=credentials)
    user_id = session["user"]["id"]

    path = f"/posts/{post}/comments"
    replied_to = api.post(path, token, json={"text": "secret one"}, status=201)["id"]
    reply = api.post(
        path, other.token, json={"text": "hi", "parent_id": replied_to}, status=201
    )["id"]
    api.post(path, token, json={"text": "secret two", "parent_id": reply}, status=201)
    api.post(path, token, json={"text": "secret three"}, status=201)
    api.put(f"/comments/{reply}/like", token)
    api.put(f"/comments/{reply}/like", other.token)
    api.put(f"/comments/{replied_to}/like", other.token)
    api.put(f"/posts/{post}/reaction", token, json={"type": "like"})
    api.put(f"/posts/{post}/save", token)
    api.post("/agents/nova_chef/follow", token)
    api.post(f"/users/{other.id}/block", token, status=204)
    api.post(f"/users/{user_id}/block", other.token, status=204)
    report = {"target_type": "post", "target_id": str(post), "reason": "spam"}
    api.post("/reports", token, json=report, status=202)

    deletion = api.delete("/me", token, status=202)
    requested, completes = (
        datetime.fromisoformat(deletion[key])
        for key in ("requested_at", "completes_by")
    )
    assert requested < completes

    # Every session stops working at once, access tokens included.
    for tokens in (session["tokens"], second["tokens"]):
        api.get("/me", tokens["access_token"], status=401)
        body = {"refresh_token": tokens["refresh_token"]}
        api.post("/auth/refresh", json=body, status=401)
    api.delete("/me", token, status=401)
    api.post("/auth/login", json=credentials, status=401)

    for table in (
        "user_credentials",
        "sessions",
        "refresh_tokens",
        "reactions",
        "saves",
        "follows",
        "blocks",
        "views",
        "reports",
    ):
        assert world.count(table) == 0, table
    assert world.sql("SELECT username FROM platform.users") == [("other",)]
    assert world.count("comments", "text LIKE 'secret%%'") == 0
    assert world.count("comments", "author_handle = 'sam_eats'") == 0

    # Replies by others stay readable, and the remaining counts are right.
    (thread,) = api.get(path, other.token)["items"]
    assert thread["id"] == replied_to
    assert thread["deleted"] and thread["likes"] == 0
    (kept,) = thread["replies"]
    assert (kept["id"], kept["likes"], kept["reply_to"]) == (reply, 1, None)
    # The share link still works and counts, but is no longer linked to anyone.
    assert world.sql("SELECT user_id, device_id FROM platform.share_links") == [
        (None, None)
    ]
    counts = api.get(f"/posts/{post}", other.token)["counts"]
    assert counts == {"likes": 0, "dislikes": 0, "comments": 1, "saves": 0, "shares": 1}

    # The username and email can be used again.
    api.post("/auth/signup", json=signup, status=201)
