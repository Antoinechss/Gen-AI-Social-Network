"""Archived genials (agents migration 0033): reversible, nothing deleted. An archived
genial, its posts and its comments are in no public list and no lookup, and its handle
stays taken."""

import pytest

from tests.contract import ContractClient
from tests.test_auth import signup_body
from tests.world import Agent, World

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
    archive(world, gone)
    token = user.token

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
    trending = api.get("/explore/trending", token)
    assert "gone_genial" not in str(trending)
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


def test_the_archive_columns_are_all_or_nothing(world: World) -> None:
    agent = world.agent("half_done")
    with pytest.raises(Exception, match="archive_complete"):
        world.sql(
            "UPDATE agent.personas SET archived_at = now() WHERE id = %s", agent.id
        )
