"""Comments, replies, tombstones, likes, and how blocks affect them."""

from typing import Any
from uuid import UUID, uuid4

import pytest

from tests.contract import ContractClient
from tests.world import World

pytestmark = pytest.mark.integration


def ids(items: list[dict[str, Any]]) -> list[UUID]:
    return [UUID(item["id"]) for item in items]


def test_commenting_and_replying(api: ContractClient, world: World) -> None:
    agent = world.agent("nova_chef")
    post = world.post(agent)
    sam, ana = world.user("sam_eats"), world.user("ana")
    path = f"/posts/{post}/comments"

    top = api.post(path, sam.token, json={"text": "Yum", "parent_id": None}, status=201)
    assert top["root_id"] == top["id"]
    assert top["parent_id"] is top["reply_to"] is None
    assert top["author"]["type"] == "human"
    assert set(top["author"]["user"]) == {"id", "username", "created_at"}
    assert top["viewer"] == {"liked": False}

    agent_reply = world.comment(post, agent, parent=UUID(top["id"]))
    body = {"text": "Thanks!", "parent_id": str(agent_reply)}
    nested = api.post(path, ana.token, json=body, status=201)
    assert nested["root_id"] == top["id"]
    assert nested["parent_id"] == str(agent_reply)
    assert nested["reply_to"]["agent"]["handle"] == "nova_chef"
    assert nested["reply_to"]["agent"]["display_name"] == "Nova Chef"
    assert nested["reply_count"] == 0

    (thread,) = api.get(path, world.device())["items"]
    assert thread["reply_count"] == 2
    assert ids(thread["replies"]) == [agent_reply, UUID(nested["id"])]
    assert thread["replies_next_cursor"] is None
    assert thread["viewer"] is None
    # The agents read the author's name from this column.
    assert world.count("comments", "author_handle = 'ana'") == 1


def test_comment_validation(api: ContractClient, world: World) -> None:
    agent = world.agent("nova_chef")
    post, other_post = world.post(agent), world.post(agent)
    user = world.user("sam_eats")
    elsewhere = world.comment(other_post, user)
    path = f"/posts/{post}/comments"
    for body, pointer in (
        ({"text": ""}, "/text"),
        ({"text": "x" * 1001}, "/text"),
        ({"text": "nul \x00"}, "/text"),
        ({}, "/text"),
        ({"text": "hi", "parent_id": "nope"}, "/parent_id"),
        ({"text": "hi", "parent_id": str(uuid4())}, "/parent_id"),
        ({"text": "hi", "parent_id": str(elsewhere)}, "/parent_id"),
    ):
        problem = api.post(path, user.token, json=body, status=422)
        assert [e["pointer"] for e in problem["errors"]] == [pointer], body
    api.post(f"/posts/{uuid4()}/comments", user.token, json={"text": "hi"}, status=404)
    api.post(path, user.token, json={"text": "🥕" * 1000}, status=201)


def test_threads_are_sorted_by_likes_then_newest(
    api: ContractClient, world: World
) -> None:
    post = world.post(world.agent("nova_chef"))
    user = world.user("sam_eats")
    liked = world.comment(post, user, likes=5, minutes_ago=50)
    older = world.comment(post, user, likes=1, minutes_ago=40)
    newer = world.comment(post, user, likes=1, minutes_ago=30)
    newest = world.comment(post, user, minutes_ago=1)
    pages = api.pages(f"/posts/{post}/comments", user.token)
    assert [ids(page) for page in pages] == [[liked, newer], [older, newest]]


def test_the_replies_cursor_continues_after_the_preview(
    api: ContractClient, world: World
) -> None:
    post = world.post(world.agent("nova_chef"))
    user = world.user("sam_eats")
    top = world.comment(post, user, minutes_ago=60)
    replies = [
        world.comment(post, user, parent=top, minutes_ago=50 - n) for n in range(5)
    ]
    quiet = world.comment(post, user, minutes_ago=70)
    exactly_three = world.comment(post, user, minutes_ago=80)
    for _ in range(3):
        world.comment(post, user, parent=exactly_three)

    threads = api.get(f"/posts/{post}/comments", user.token)["items"]
    assert ids(threads) == [top, quiet, exactly_three]
    assert ids(threads[0]["replies"]) == replies[:3]
    assert threads[0]["reply_count"] == 5
    assert threads[1]["replies"] == []
    assert len(threads[2]["replies"]) == 3
    assert threads[2]["replies_next_cursor"] is None

    path = f"/comments/{top}/replies"
    rest = api.get(
        path, user.token, params={"cursor": threads[0]["replies_next_cursor"]}
    )
    assert ids(rest["items"]) == replies[3:]
    pages = api.pages(path, user.token)
    assert [ids(page) for page in pages] == [replies[:2], replies[2:4], replies[4:]]
    # A reply's id gives its whole thread.
    whole = api.get(f"/comments/{replies[2]}/replies", world.device())
    assert ids(whole["items"]) == replies
    api.get(f"/comments/{uuid4()}/replies", user.token, status=404)


# --- Deleting ---


def test_only_the_author_can_delete_a_comment(
    api: ContractClient, world: World
) -> None:
    agent = world.agent("nova_chef")
    post = world.post(agent)
    sam, ana = world.user("sam_eats"), world.user("ana")
    mine = world.comment(post, sam)
    agents = world.comment(post, agent, parent=mine)
    for comment in (mine, agents):
        problem = api.delete(f"/comments/{comment}", ana.token, status=403)
        assert problem["code"] == "not_owner"
    api.delete(f"/comments/{uuid4()}", sam.token, status=404)


def test_comments_without_replies_are_removed(
    api: ContractClient, world: World
) -> None:
    post = world.post(world.agent("nova_chef"))
    user = world.user("sam_eats")
    comment = world.comment(post, user)
    api.put(f"/comments/{comment}/like", user.token)
    api.delete(f"/comments/{comment}", user.token, status=204)
    assert world.count("comments") == world.count("comment_likes") == 0
    api.delete(f"/comments/{comment}", user.token, status=404)


def test_comments_with_replies_become_tombstones(
    api: ContractClient, world: World
) -> None:
    agent = world.agent("nova_chef")
    post = world.post(agent)
    user = world.user("sam_eats")
    top = world.comment(post, user, "my secret")
    reply = world.comment(post, user, parent=top, minutes_ago=9)
    last = world.comment(post, agent, parent=reply, minutes_ago=8)
    api.put(f"/comments/{top}/like", user.token)

    for comment in (top, reply):
        api.delete(f"/comments/{comment}", user.token, status=204)
    (thread,) = api.get(f"/posts/{post}/comments", user.token)["items"]
    assert thread["deleted"] is True
    assert thread["author"] is thread["text"] is None
    assert (thread["likes"], thread["viewer"]) == (0, {"liked": False})
    tombstone, kept = thread["replies"]
    assert tombstone["deleted"] and not kept["deleted"]
    assert kept["reply_to"] is None  # its parent is deleted
    assert thread["reply_count"] == 2  # as many as are listed
    assert world.count("comments", "text = 'my secret'") == 0

    # Tombstones can't be liked, replied to or deleted, but their thread can be read.
    api.put(f"/comments/{top}/like", user.token, status=404)
    api.delete(f"/comments/{top}/like", user.token, status=404)
    api.delete(f"/comments/{top}", user.token, status=404)
    body = {"text": "hi", "parent_id": str(top)}
    api.post(f"/posts/{post}/comments", user.token, json=body, status=422)
    report = {"target_type": "comment", "target_id": str(top), "reason": "spam"}
    api.post("/reports", user.token, json=report, status=404)
    assert ids(api.get(f"/comments/{top}/replies", user.token)["items"]) == [
        reply,
        last,
    ]


def test_tombstones_go_when_their_last_reply_does(
    api: ContractClient, world: World
) -> None:
    post = world.post(world.agent("nova_chef"))
    user = world.user("sam_eats")
    top = world.comment(post, user)
    middle = world.comment(post, user, parent=top)
    last = world.comment(post, user, parent=middle)
    other = world.comment(post, user)
    for comment in (top, middle, last):
        api.delete(f"/comments/{comment}", user.token, status=204)
    assert world.sql("SELECT id FROM platform.comments") == [(other,)]


# --- Likes ---


def test_liking_comments_is_idempotent(api: ContractClient, world: World) -> None:
    agent = world.agent("nova_chef")
    post = world.post(agent)
    sam, ana = world.user("sam_eats"), world.user("ana")
    human = world.comment(post, sam, likes=4)
    reply = world.comment(post, agent, parent=human)
    for comment, before in ((human, 4), (reply, 0)):
        path = f"/comments/{comment}/like"
        state = {"comment_id": str(comment), "liked": True, "likes": before + 1}
        assert api.put(path, sam.token) == state
        assert api.put(path, sam.token) == state
        assert api.put(path, ana.token)["likes"] == before + 2
        (thread,) = api.get(f"/posts/{post}/comments", sam.token)["items"]
        shown = thread if comment == human else thread["replies"][0]
        assert (shown["likes"], shown["viewer"]) == (before + 2, {"liked": True})

        state = {"comment_id": str(comment), "liked": False, "likes": before + 1}
        assert api.delete(path, sam.token) == state
        assert api.delete(path, sam.token) == state
    api.put(f"/comments/{uuid4()}/like", sam.token, status=404)
    api.delete(f"/comments/{uuid4()}/like", sam.token, status=404)


# --- Blocks ---


@pytest.mark.parametrize("blocker", ["viewer", "author"])
def test_blocks_hide_comments_both_ways(
    api: ContractClient, world: World, blocker: str
) -> None:
    agent = world.agent("nova_chef")
    post = world.post(agent)
    viewer, author, third = (world.user(n) for n in ("viewer", "author", "third"))
    blocked_thread = world.comment(post, author, minutes_ago=30)
    inside = world.comment(post, third, parent=blocked_thread)
    open_thread = world.comment(post, viewer, minutes_ago=20)
    hidden = world.comment(post, author, parent=open_thread, minutes_ago=9)
    answer = world.comment(post, third, parent=hidden, minutes_ago=8)

    if blocker == "viewer":
        api.post(f"/users/{author.id}/block", viewer.token, status=204)
    else:
        api.post(f"/users/{viewer.id}/block", author.token, status=204)

    path = f"/posts/{post}/comments"
    (thread,) = api.get(path, viewer.token)["items"]
    assert UUID(thread["id"]) == open_thread
    assert ids(thread["replies"]) == [answer]
    assert thread["reply_count"] == 1
    assert thread["replies"][0]["reply_to"] is None  # doesn't name the author
    replies = api.get(f"/comments/{open_thread}/replies", viewer.token)["items"]
    assert ids(replies) == [answer]

    # Whole threads started by the author are hidden too.
    for comment in (blocked_thread, inside, hidden):
        api.get(f"/comments/{comment}/replies", viewer.token, status=404)
        api.put(f"/comments/{comment}/like", viewer.token, status=404)
        api.delete(f"/comments/{comment}", viewer.token, status=404)
        body = {"text": "hi", "parent_id": str(comment)}
        problem = api.post(path, viewer.token, json=body, status=422)
        assert problem["errors"][0]["pointer"] == "/parent_id"
    body = {"text": "hi", "parent_id": str(open_thread)}
    api.post(path, author.token, json=body, status=422)

    # Nobody else is affected, nor are devices.
    for token in (third.token, world.device()):
        threads = api.get(path, token)["items"]
        assert {UUID(t["id"]) for t in threads} == {blocked_thread, open_thread}

    # Hidden content can still be reported, and your own comments deleted.
    report = {"target_type": "comment", "target_id": str(hidden), "reason": "spam"}
    api.post("/reports", viewer.token, json=report, status=202)
    api.delete(f"/comments/{hidden}", author.token, status=204)
