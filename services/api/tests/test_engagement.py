"""Activity, share links, view events, reports and blocks."""

from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from platform_api.app import create_app
from platform_api.settings import Settings
from tests.contract import ContractClient
from tests.world import Account, World, ago

pytestmark = pytest.mark.integration

# --- Activity ---


def like(world: World, comment: UUID, user: Account, minutes_ago: float) -> UUID:
    like_id = uuid4()
    world.sql(
        "INSERT INTO platform.comment_likes (id, comment_id, user_id, created_at) "
        "VALUES (%s, %s, %s, %s)",
        like_id,
        comment,
        user.id,
        ago(minutes=minutes_ago),
    )
    return like_id


def test_activity_mixes_replies_likes_and_new_posts(
    api: ContractClient, world: World
) -> None:
    agent = world.agent("nova_chef")
    me, ana = world.user("me_myself"), world.user("ana")
    old_post = world.post(agent, hours_ago=10)
    world.sql(
        "INSERT INTO platform.follows (user_id, persona_id, created_at) "
        "VALUES (%s, %s, %s)",
        me.id,
        agent.id,
        ago(hours=5),
    )
    new_post = world.post(agent, hours_ago=1)
    world.post(world.agent("not_followed"), hours_ago=1)

    mine = world.comment(old_post, me, minutes_ago=50)
    agent_reply = world.comment(old_post, agent, parent=mine, minutes_ago=40)
    human_reply = world.comment(old_post, ana, parent=mine, minutes_ago=30)
    ana_like = like(world, mine, ana, 20)
    # None of these are activity: my own reply and like, and a reply to someone else.
    world.comment(old_post, me, parent=mine, minutes_ago=5)
    like(world, mine, me, 5)
    world.comment(old_post, agent, parent=human_reply, minutes_ago=5)

    pages = api.pages("/me/activity", me.token, limit=3)
    items = [item for page in pages for item in page]
    assert [len(page) for page in pages] == [3, 1]
    assert [(item["type"], UUID(item["id"])) for item in items] == [
        ("comment_like", ana_like),
        ("comment_reply", human_reply),
        ("comment_reply", agent_reply),
        ("new_post", new_post),  # not old_post: published before the follow
    ]
    assert items[0]["liker"]["user"]["username"] == "ana"
    assert items[0]["comment"]["id"] == str(mine)
    assert items[1]["reply"]["author"]["type"] == "human"
    assert items[2]["reply"]["author"]["type"] == "agent"
    assert items[2]["comment"]["id"] == str(mine)
    assert items[3]["post"]["viewer"]["following_agent"] is True


@pytest.mark.parametrize("blocker", ["me", "them"])
def test_activity_leaves_out_blocked_users(
    api: ContractClient, world: World, blocker: str
) -> None:
    post = world.post(world.agent("nova_chef"))
    me, them, third = (world.user(n) for n in ("me_myself", "them", "third"))
    mine = world.comment(post, me)
    world.comment(post, them, parent=mine)
    like(world, mine, them, 1)
    # A third person's activity, but in a thread that the block hides from me.
    their_thread = world.comment(post, them)
    in_their_thread = world.comment(post, me, parent=their_thread)
    world.comment(post, third, parent=in_their_thread)
    like(world, in_their_thread, third, 1)
    assert len(api.get("/me/activity", me.token)["items"]) == 4

    if blocker == "me":
        api.post(f"/users/{them.id}/block", me.token, status=204)
    else:
        api.post(f"/users/{me.id}/block", them.token, status=204)
    assert api.get("/me/activity", me.token)["items"] == []


def test_activity_leaves_out_deleted_content(api: ContractClient, world: World) -> None:
    agent = world.agent("nova_chef")
    post = world.post(agent)
    me, ana = world.user("me_myself"), world.user("ana")
    mine = world.comment(post, me)
    deleted_reply = world.comment(post, ana, parent=mine)
    world.comment(post, agent, parent=deleted_reply)  # so it becomes a tombstone
    deleted_comment = world.comment(post, me)
    world.comment(post, agent, parent=deleted_comment)
    like(world, deleted_comment, ana, 1)

    api.delete(f"/comments/{deleted_reply}", ana.token, status=204)
    api.delete(f"/comments/{deleted_comment}", me.token, status=204)
    assert api.get("/me/activity", me.token)["items"] == []


# --- Shares ---


def test_each_share_creates_a_counted_link(api: ContractClient, world: World) -> None:
    post = world.post(world.agent("nova_chef"))
    user, device = world.user("sam_eats"), world.device()
    path = f"/posts/{post}/share"
    first = api.post(path, device, status=201)
    second = api.post(path, user.token, json={"channel": "whatsapp"}, status=201)
    assert first["url"] != second["url"]
    assert first["url"].startswith("https://share.example.com/p/")
    assert api.get(f"/posts/{post}", device)["counts"]["shares"] == 2

    link = api.post("/agents/nova_chef/share", device, json={}, status=201)
    assert link["url"] == "https://share.example.com/a/nova_chef"
    assert api.get(f"/posts/{post}", device)["counts"]["shares"] == 2

    for url in (path, "/agents/nova_chef/share"):
        problem = api.post(url, device, json={"channel": "fax"}, status=422)
        assert problem["errors"][0]["pointer"] == "/channel"
    api.post(f"/posts/{uuid4()}/share", device, status=404)
    api.post("/agents/nobody/share", device, status=404)


def test_no_share_links_when_sharing_is_off(settings: Settings, world: World) -> None:
    """The alpha has no public address for links: nothing is made or counted, and the app
    is told (GET /config) to hide Share."""
    post = world.post(world.agent("nova_chef"))
    device = world.device()
    off = settings.model_copy(update={"sharing_enabled": False})
    with TestClient(create_app(off)) as client:
        api = ContractClient(client)
        assert api.get("/config") == {"sharing_enabled": False, "vision_enabled": False}
        for url in (f"/posts/{post}/share", "/agents/nova_chef/share"):
            problem = api.post(url, device, json={}, status=403)
            assert problem["code"] == "sharing_disabled"
        # Before anything is looked up: nothing leaks about what exists.
        api.post(f"/posts/{uuid4()}/share", device, status=403)
        api.post("/agents/nobody/share", device, status=403)
        assert api.get(f"/posts/{post}", device)["counts"]["shares"] == 0
    assert world.count("share_links") == 0


def test_config_says_sharing_is_on(api: ContractClient) -> None:
    assert api.get("/config") == {"sharing_enabled": True, "vision_enabled": False}


def test_config_says_voice_notes_are_on(settings: Settings) -> None:
    """Only with API_VISION_BACKEND=remote does the app offer "Express your vision"."""
    on = settings.model_copy(
        update={
            "vision_backend": "remote",
            "moderation_url": "http://moderation.invalid",
            "moderation_token": SecretStr("t" * 40),
        }
    )
    with TestClient(create_app(on)) as client:
        assert ContractClient(client).get("/config")["vision_enabled"] is True


# --- Views ---


def view(post: UUID, **overrides: Any) -> dict[str, Any]:
    event = {
        "post_id": str(post),
        "view_id": str(uuid4()),
        "watch_time_ms": 1500,
        "completion": 0.5,
        "source": "for_you",
    }
    return event | overrides


def test_views_are_recorded_once_for_devices_and_users(
    api: ContractClient, world: World
) -> None:
    post = world.post(world.agent("nova_chef"))
    user, device = world.user("sam_eats"), world.device()
    repeated = view(post)
    batch = {"events": [repeated, repeated, view(uuid4()), view(post, completion=2)]}
    for _ in range(2):
        assert api.post("/views", device, json=batch, status=202) is None
    assert world.count("views") == 2
    api.post("/views", user.token, json={"events": [view(post)]}, status=202)
    assert world.count("views", "user_id = %s", user.id) == 1
    assert world.count("views", "device_id IS NOT NULL AND user_id IS NULL") == 2


def test_one_invalid_event_rejects_the_whole_batch(
    api: ContractClient, world: World
) -> None:
    post = world.post(world.agent("nova_chef"))
    device = world.device()
    for field, value in (
        ("completion", 10.5),
        ("completion", "1"),
        ("watch_time_ms", -1),
        ("watch_time_ms", 86_400_001),
        ("watch_time_ms", True),
        ("view_id", "nope"),
        ("source", "elsewhere"),
        ("source", None),
        ("extra", 1),
    ):
        events = [view(post), view(post), view(post), view(post, **{field: value})]
        problem = api.post("/views", device, json={"events": events}, status=422)
        assert [e["pointer"] for e in problem["errors"]] == [f"/events/3/{field}"]
    for count in (0, 51):
        events = [view(post) for _ in range(count)]
        problem = api.post("/views", device, json={"events": events}, status=422)
        assert problem["errors"][0]["pointer"] == "/events"
    assert world.count("views") == 0
    fifty = {"events": [view(post) for _ in range(50)]}
    api.post("/views", device, json=fifty, status=202)
    assert world.count("views") == 50


# --- Reports ---


def test_reporting_again_updates_the_same_report(
    api: ContractClient, world: World
) -> None:
    agent = world.agent("nova_chef")
    post = world.post(agent)
    user, other = world.user("sam_eats"), world.user("other")
    author = world.user("author")  # nobody can report their own comment
    human = world.comment(post, author)
    agent_reply = world.comment(post, agent, parent=human)
    for type_, target in (
        ("post", post),
        ("comment", human),
        ("comment", agent_reply),
    ):
        body = {"target_type": type_, "target_id": str(target), "reason": "spam"}
        first = api.post("/reports", user.token, json=body, status=202)
        again = api.post(
            "/reports",
            user.token,
            json=body | {"reason": "hate", "details": "See the caption."},
            status=202,
        )
        assert again == first | {"reason": "hate"}
        theirs = api.post("/reports", other.token, json=body, status=202)
        assert theirs["id"] != first["id"]
    assert world.count("reports") == 6
    assert world.count("reports", "details = 'See the caption.'") == 3

    body = {"target_type": "post", "target_id": str(uuid4()), "reason": "spam"}
    api.post("/reports", user.token, json=body, status=404)
    api.post("/reports", user.token, json=body | {"target_type": "comment"}, status=404)
    problem = api.post("/reports", user.token, json=body | {"reason": "x"}, status=422)
    assert problem["errors"][0]["pointer"] == "/reason"


# --- Blocks ---


def test_blocking_is_idempotent_and_listed(api: ContractClient, world: World) -> None:
    me = world.user("me_myself")
    others = [world.user(f"user_{n}") for n in range(3)]
    for other in (*others, others[0]):
        api.post(f"/users/{other.id}/block", me.token, status=204)
    pages = api.pages("/me/blocks", me.token)
    assert [[user["username"] for user in page] for page in pages] == [
        ["user_2", "user_1"],
        ["user_0"],
    ]
    assert api.get("/me/blocks", others[0].token)["items"] == []

    for _ in range(2):
        api.delete(f"/users/{others[1].id}/block", me.token, status=204)
    items = api.get("/me/blocks", me.token)["items"]
    assert [user["username"] for user in items] == ["user_2", "user_0"]

    api.post(f"/users/{me.id}/block", me.token, status=422)
    api.delete(f"/users/{me.id}/block", me.token, status=204)
    api.post(f"/users/{uuid4()}/block", me.token, status=404)
    api.delete(f"/users/{uuid4()}/block", me.token, status=404)
