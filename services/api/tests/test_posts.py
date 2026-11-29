"""Posts, reactions and saves."""

from typing import Any
from uuid import UUID, uuid4

import pytest

from tests.contract import ContractClient
from tests.world import World

pytestmark = pytest.mark.integration


def ids(items: list[dict[str, Any]]) -> list[UUID]:
    return [UUID(item["id"]) for item in items]


def test_a_post_as_seen_by_a_device_and_by_a_user(
    api: ContractClient, world: World
) -> None:
    agent = world.agent("nova_chef")
    post = world.post(agent, format="video")
    user = world.user("sam_eats")

    body = api.get(f"/posts/{post}", world.device())
    assert body["viewer"] is None
    assert body["ai_generated"] is True
    assert body["agent"]["handle"] == "nova_chef"
    assert body["agent"]["display_name"] == "Nova Chef"
    assert body["hashtags"] == ["#hello"]
    assert body["media"]["type"] == "video"
    assert body["media"]["duration_s"] == 6
    assert body["published_at"].endswith("Z")

    body = api.get(f"/posts/{post}", user.token)
    assert body["viewer"] == {
        "liked": False,
        "disliked": False,
        "saved": False,
        "following_agent": False,
    }


@pytest.mark.parametrize("status", ["pending_review", "rejected"])
def test_unpublished_posts_are_never_visible(
    api: ContractClient, world: World, status: Any
) -> None:
    agent = world.agent("nova_chef")
    hidden = world.post(agent, status=status)
    user = world.user("sam_eats")
    comment = world.comment(hidden, user)
    world.sql(
        "INSERT INTO platform.saves (user_id, post_id) VALUES (%s, %s)",
        user.id,
        hidden,
    )
    world.sql(
        "INSERT INTO platform.reactions (user_id, post_id, type) "
        "VALUES (%s, %s, 'like')",
        user.id,
        hidden,
    )
    api.post("/agents/nova_chef/follow", user.token)
    token = user.token

    for path in (
        "/feed/for-you",
        "/feed/following",
        "/explore/trending",
        "/agents/nova_chef/posts",
        "/me/saved",
        "/me/liked",
        "/me/activity",
    ):
        assert api.get(path, token)["items"] == [], path

    profile = api.get("/agents/nova_chef", token)
    assert (profile["posts_count"], profile["likes_count"]) == (0, 0)

    path = f"/posts/{hidden}"
    api.get(path, token, status=404)
    api.get(f"{path}/comments", token, status=404)
    api.post(f"{path}/comments", token, json={"text": "hi"}, status=404)
    api.post(f"{path}/share", token, status=404)
    api.put(f"{path}/reaction", token, json={"type": "like"}, status=404)
    api.delete(f"{path}/reaction", token, status=404)
    api.put(f"{path}/save", token, status=404)
    api.delete(f"{path}/save", token, status=404)
    api.get(f"/comments/{comment}/replies", token, status=404)
    api.put(f"/comments/{comment}/like", token, status=404)
    api.delete(f"/comments/{comment}/like", token, status=404)
    api.delete(f"/comments/{comment}", token, status=404)
    for type_, target in (("post", hidden), ("comment", comment)):
        report = {"target_type": type_, "target_id": str(target), "reason": "spam"}
        api.post("/reports", token, json=report, status=404)
    event = {
        "post_id": str(hidden),
        "view_id": str(uuid4()),
        "watch_time_ms": 1,
        "completion": 1,
    }
    api.post("/views", token, json={"events": [event]}, status=202)
    assert world.count("views") == 0


def test_unknown_and_malformed_post_ids_are_404(
    api: ContractClient, world: World
) -> None:
    device = world.device()
    assert api.get(f"/posts/{uuid4()}", device, status=404)["code"] == "not_found"
    api.get("/posts/not-a-uuid", device, status=404)


def test_like_and_dislike_replace_each_other(api: ContractClient, world: World) -> None:
    post = world.post(world.agent("nova_chef"))
    user, other = world.user("sam_eats"), world.user("other")
    path = f"/posts/{post}/reaction"

    api.put(path, other.token, json={"type": "like"})
    body = api.put(path, user.token, json={"type": "like"})
    assert body["viewer"]["liked"] and not body["viewer"]["disliked"]
    assert (body["counts"]["likes"], body["counts"]["dislikes"]) == (2, 0)
    assert api.put(path, user.token, json={"type": "like"}) == body  # idempotent

    body = api.put(path, user.token, json={"type": "dislike"})
    assert body["viewer"]["disliked"] and not body["viewer"]["liked"]
    assert (body["counts"]["likes"], body["counts"]["dislikes"]) == (1, 1)
    assert api.get("/me/liked", user.token)["items"] == []  # dislikes aren't listed

    body = api.delete(path, user.token)
    assert (body["counts"]["likes"], body["counts"]["dislikes"]) == (1, 0)
    assert api.delete(path, user.token) == body  # idempotent

    problem = api.put(path, user.token, json={"type": "love"}, status=422)
    assert problem["errors"][0]["pointer"] == "/type"


def test_saving_is_idempotent_and_listed_most_recent_first(
    api: ContractClient, world: World
) -> None:
    agent = world.agent("nova_chef")
    posts = [world.post(agent, hours_ago=n) for n in (1, 2, 3)]
    user = world.user("sam_eats")
    for post in posts:
        api.put(f"/posts/{post}/save", user.token)
    body = api.put(f"/posts/{posts[0]}/save", user.token)  # already saved: no change
    assert body["viewer"]["saved"] and body["counts"]["saves"] == 1

    pages = api.pages("/me/saved", user.token)
    assert [ids(page) for page in pages] == [[posts[2], posts[1]], [posts[0]]]

    body = api.delete(f"/posts/{posts[0]}/save", user.token)
    assert not body["viewer"]["saved"] and body["counts"]["saves"] == 0
    assert api.delete(f"/posts/{posts[0]}/save", user.token) == body


def test_liked_posts_are_listed_most_recently_liked_first(
    api: ContractClient, world: World
) -> None:
    agent = world.agent("nova_chef")
    posts = [world.post(agent, hours_ago=n) for n in (1, 2, 3)]
    user = world.user("sam_eats")
    for post in (*posts, posts[0]):  # liking posts[0] again doesn't move it
        api.put(f"/posts/{post}/reaction", user.token, json={"type": "like"})
    pages = api.pages("/me/liked", user.token)
    assert [ids(page) for page in pages] == [[posts[2], posts[1]], [posts[0]]]


def test_counts_only_include_what_is_visible(api: ContractClient, world: World) -> None:
    agent = world.agent("nova_chef")
    post = world.post(agent)
    user = world.user("sam_eats")
    top = world.comment(post, user)
    world.comment(post, agent, parent=top)
    api.post(f"/posts/{post}/share", world.device(), status=201)
    api.delete(f"/comments/{top}", user.token, status=204)  # now a tombstone

    counts = api.get(f"/posts/{post}", user.token)["counts"]
    assert counts == {"likes": 0, "dislikes": 0, "comments": 1, "saves": 0, "shares": 1}
