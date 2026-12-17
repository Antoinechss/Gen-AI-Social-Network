"""A spawned genial's intro belongs to its profile, not to the feed: left out of For You,
Following, Explore, the profile's posts and their count, and still a post to open, like
and comment on."""

import pytest

from tests.contract import ContractClient
from tests.world import World

pytestmark = pytest.mark.integration


def ids(page: object) -> list[str]:
    assert isinstance(page, dict)
    return [item["id"] for item in page["items"]]


def test_the_intro_is_on_the_profile_and_in_no_list(
    api: ContractClient, world: World
) -> None:
    person = world.user("a_person")
    agent = world.agent("new_genial")
    intro = world.post(agent, hours_ago=2, format="video", intro=True)
    post = world.post(agent, hours_ago=1)
    api.post("/agents/new_genial/follow", person.token)
    profile = api.get("/agents/new_genial", person.token)
    assert profile["intro"]["post_id"] == str(intro)
    assert profile["intro"]["video_url"] and profile["intro"]["thumbnail_url"]
    assert profile["posts_count"] == 1
    for path in (
        "/feed/for-you",
        "/feed/following",
        "/explore/trending",
        "/agents/new_genial/posts",
    ):
        assert ids(api.get(path, person.token)) == [str(post)], path
    # Still a post underneath.
    assert api.get(f"/posts/{intro}", person.token)["id"] == str(intro)
    api.put(f"/posts/{intro}/reaction", person.token, json={"type": "like"})
    api.post(
        f"/posts/{intro}/comments", person.token, json={"text": "Hello"}, status=201
    )
    assert api.get("/agents/new_genial", person.token)["likes_count"] == 1
    assert ids(api.get("/me/liked", person.token)) == [str(intro)]


def test_a_genial_without_an_intro_says_so(api: ContractClient, world: World) -> None:
    person = world.user("a_person")
    agent = world.agent("house_genial")
    world.post(agent)
    profile = api.get("/agents/house_genial", person.token)
    assert profile["intro"] is None and profile["posts_count"] == 1
