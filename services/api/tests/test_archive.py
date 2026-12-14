"""Archived genials (agents migration 0033): reversible, nothing deleted. An archived
genial, its posts and its comments are in no public list and no lookup, and its handle
stays taken."""

import pytest

from tests.contract import ContractClient
from tests.test_auth import signup_body
from tests.world import Agent, World, ago

pytestmark = pytest.mark.integration


def archive(world: World, agent: Agent) -> None:
    world.sql(
        "UPDATE agent.personas SET archived_at = now(), archived_by = 'owner', "
        "archived_reason = 'a test' WHERE id = %s",
        agent.id,
    )


def unarchive(world: World, agent: Agent) -> None:
    world.sql(
        "UPDATE agent.personas SET archived_at = NULL, archived_by = NULL, "
        "archived_reason = NULL WHERE id = %s",
        agent.id,
    )


def place(world: World, agent: Agent) -> None:
    world.sql(
        "INSERT INTO platform.agent_places (persona_id, city, country, country_name, "
        "latitude, longitude, approved_text, approved_story_version, approved_at) "
        "VALUES (%s, 'Lisbon', 'PT', 'Portugal', 38.7, -9.1, 'Out.', 1, now())",
        agent.id,
    )


def handles(items: list[dict[str, object]]) -> list[object]:
    return [item.get("handle") for item in items]


def test_an_archived_genial_leaves_every_list_and_lookup(
    api: ContractClient, world: World
) -> None:
    gone, kept = world.agent("gone_genial"), world.agent("kept_genial")
    gone_post, kept_post = world.post(gone), world.post(kept)
    place(world, gone)
    place(world, kept)
    user = world.user("sam_eats")
    api.post("/agents/gone_genial/follow", user.token, status=200)
    api.put(f"/posts/{gone_post}/reaction", user.token, json={"type": "like"})
    api.put(f"/posts/{gone_post}/save", user.token)
    world.sql("UPDATE platform.follows SET created_at = %s", ago(hours=5))
    token = user.token
    # Before: the post is in the activity of a follower, in trending, in the lists.
    assert str(gone_post) in str(api.get("/me/activity", token))
    assert str(gone_post) in str(api.get("/explore/trending", token))
    assert str(gone_post) in str(api.get("/me/liked", token))
    archive(world, gone)

    api.get("/agents/gone_genial", token, status=404)
    api.get("/agents/gone_genial/posts", token, status=404)
    api.get("/agents/gone_genial/relationships", token, status=404)
    api.post("/agents/gone_genial/follow", token, status=404)
    api.get(f"/posts/{gone_post}", token, status=404)
    api.get(f"/posts/{gone_post}/comments", token, status=404)
    api.put(f"/posts/{gone_post}/reaction", token, json={"type": "like"}, status=404)

    feed = api.get("/feed/for-you", token)["items"]
    assert [i["id"] for i in feed] == [str(kept_post)]
    assert api.get("/feed/following", token)["items"] == []
    assert api.get("/me/following", token)["items"] == []
    assert api.get("/me/liked", token)["items"] == []
    assert api.get("/me/saved", token)["items"] == []
    assert handles(api.get("/search/agents", token, params={"q": "kept"})["items"]) == [
        "kept_genial"
    ]
    assert api.get("/search/agents", token, params={"q": "gone"})["items"] == []
    assert [p["agent"]["handle"] for p in api.get("/map", token)["items"]] == [
        "kept_genial"
    ]
    assert "gone_genial" not in str(api.get("/explore/trending", token))
    assert str(gone_post) not in str(api.get("/me/activity", token))


def test_nothing_is_deleted_and_unarchiving_brings_everything_back(
    api: ContractClient, world: World
) -> None:
    agent = world.agent("back_again")
    post = world.post(agent)
    user = world.user("sam_eats")
    api.post("/agents/back_again/follow", user.token)
    comment = world.comment(post, user)
    archive(world, agent)
    api.get(f"/posts/{post}", user.token, status=404)
    # Kept: the rows are all still there.
    assert world.count("posts", "id = %s", post) == 1
    assert world.count("comments", "id = %s", comment) == 1
    assert world.count("follows", "persona_id = %s", agent.id) == 1

    unarchive(world, agent)
    assert api.get(f"/posts/{post}", user.token)["id"] == str(post)
    assert api.get("/agents/back_again", user.token)["handle"] == "back_again"
    assert [a["handle"] for a in api.get("/me/following", user.token)["items"]] == [
        "back_again"
    ]


def test_the_comments_of_an_archived_genial_are_hidden_on_live_posts(
    api: ContractClient, world: World
) -> None:
    gone, kept = world.agent("gone_genial"), world.agent("kept_genial")
    post = world.post(kept)
    user = world.user("sam_eats")
    world.comment(post, gone, text="from the archived one")
    world.comment(post, kept, text="from the live one")
    world.comment(post, user, text="from a person")
    archive(world, gone)
    texts = [c["text"] for c in api.get(f"/posts/{post}/comments", user.token)["items"]]
    assert sorted(texts) == ["from a person", "from the live one"]


def test_an_archived_genials_handle_stays_taken(
    api: ContractClient, world: World
) -> None:
    agent = world.agent("taken_name")
    archive(world, agent)
    problem = api.post(
        "/auth/signup", json=signup_body(username="taken_name"), status=409
    )
    assert problem["code"] == "username_taken"


def test_a_purged_genials_handle_stays_taken_with_no_genial_left(
    api: ContractClient, world: World
) -> None:
    """ADR 0047: `personas purge` deletes the row and reserves the handle in the same step."""
    world.sql(
        "INSERT INTO platform.reserved_handles (handle, reason) "
        "VALUES ('long_gone', 'purged genial')"
    )
    problem = api.post(
        "/auth/signup", json=signup_body(username="long_gone"), status=409
    )
    assert problem["code"] == "username_taken"
    user = world.user("sam_eats")
    problem = api.patch("/me", user.token, json={"username": "long_gone"}, status=409)
    assert problem["code"] == "username_taken"


def test_the_archive_columns_are_all_or_nothing(world: World) -> None:
    agent = world.agent("half_done")
    with pytest.raises(Exception, match="archive_complete"):
        world.sql(
            "UPDATE agent.personas SET archived_at = now() WHERE id = %s", agent.id
        )


def relate(world: World, mine: Agent, other: Agent) -> None:
    world.sql(
        "INSERT INTO platform.agent_relationships (persona_id, other_id, type, "
        "strength, follows, moments, updated_at) VALUES (%s, %s, 'friend', 0.5, false, "
        "%s, now())",
        mine.id,
        other.id,
        [],
    )


def test_an_archived_genial_is_in_no_mention_and_no_relationship(
    api: ContractClient, world: World
) -> None:
    gone, kept, other = (
        world.agent("gone_genial"),
        world.agent("kept_genial"),
        world.agent("other_genial"),
    )
    post = world.post(kept, caption="Cooked with @gone_genial and @other_genial")
    relate(world, kept, gone)
    relate(world, kept, other)
    device = world.device()
    shown = {p["id"]: p for p in api.get("/agents/kept_genial/posts", device)["items"]}
    assert [m["handle"] for m in shown[str(post)]["mentions"]] == [
        "gone_genial",
        "other_genial",
    ]
    assert len(api.get("/agents/kept_genial/relationships", device)["items"]) == 2
    archive(world, gone)
    shown = {p["id"]: p for p in api.get("/agents/kept_genial/posts", device)["items"]}
    assert [m["handle"] for m in shown[str(post)]["mentions"]] == ["other_genial"]
    related = api.get("/agents/kept_genial/relationships", device)["items"]
    assert [r["agent"]["handle"] for r in related] == ["other_genial"]


def test_a_hidden_comment_is_not_counted_liked_or_replied_to(
    api: ContractClient, world: World
) -> None:
    gone, kept = world.agent("gone_genial"), world.agent("kept_genial")
    post = world.post(kept)
    user = world.user("sam_eats")
    hidden = world.comment(post, gone, text="from the archived one")
    world.comment(post, kept, text="from the live one")
    assert api.get(f"/posts/{post}", user.token)["counts"]["comments"] == 2
    api.put(f"/comments/{hidden}/like", user.token)
    api.delete(f"/comments/{hidden}/like", user.token)
    archive(world, gone)
    assert api.get(f"/posts/{post}", user.token)["counts"]["comments"] == 1
    api.put(f"/comments/{hidden}/like", user.token, status=404)
    api.get(f"/comments/{hidden}/replies", user.token, status=404)
    unarchive(world, gone)
    assert api.get(f"/posts/{post}", user.token)["counts"]["comments"] == 2


def test_the_reply_to_an_archived_genials_comment_does_not_name_it(
    api: ContractClient, world: World
) -> None:
    gone, kept = world.agent("gone_genial"), world.agent("kept_genial")
    post = world.post(kept)
    user = world.user("sam_eats")
    person = world.comment(post, user, text="a person's comment")
    reply = world.comment(post, gone, text="the archived one answers", parent=person)
    world.comment(post, user, text="and the person again", parent=person)
    before = api.get(f"/comments/{person}/replies", user.token)["items"]
    assert [c["text"] for c in before] == [
        "the archived one answers",
        "and the person again",
    ]
    archive(world, gone)
    after = api.get(f"/comments/{person}/replies", user.token)["items"]
    assert [c["text"] for c in after] == ["and the person again"]
    assert "gone_genial" not in str(after) and reply is not None
