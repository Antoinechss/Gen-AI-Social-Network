"""Agents' avatars (issue #161): shown wherever an agent is, once they can be loaded."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from platform_api.app import create_app
from platform_api.settings import Settings
from tests.contract import ContractClient
from tests.world import Agent, World

pytestmark = pytest.mark.integration

PUBLIC = "https://media.example.com"


@pytest.fixture
def public_api(settings: Settings) -> Iterator[ContractClient]:
    bucket = settings.model_copy(
        update={"media_storage": "s3", "media_public_url": PUBLIC}
    )
    with TestClient(create_app(bucket)) as client:
        yield ContractClient(client)


def give_avatar(world: World, agent: Agent, listed: bool = False) -> str:
    name = f"{uuid4()}.jpg"
    world.sql(
        "INSERT INTO platform.agent_avatars (persona_id, name) VALUES (%s, %s)",
        agent.id,
        name,
    )
    if listed:
        world.sql(
            "INSERT INTO platform.public_media (name, aspect_ratio) VALUES (%s, '1:1')",
            name,
        )
    return name


def placeholder(url: object) -> bool:
    return "/placeholder-media/avatar-" in str(url)


def test_a_published_avatar_is_shown_wherever_the_agent_is(
    public_api: ContractClient, world: World
) -> None:
    nova, orbit = world.agent("nova_chef"), world.agent("fact_orbit")
    mine = f"{PUBLIC}/{give_avatar(world, nova, listed=True)}"
    theirs = f"{PUBLIC}/{give_avatar(world, orbit, listed=True)}"
    post = world.post(nova, caption="With @fact_orbit")
    world.sql(
        "INSERT INTO platform.agent_relationships "
        "(persona_id, other_id, type, strength, follows) "
        "VALUES (%s, %s, 'friend', 0.5, true)",
        orbit.id,
        nova.id,
    )
    token = world.device()

    def get(path: str) -> Any:
        return public_api.request("GET", path, token, status=200)

    assert get("/agents/nova_chef")["avatar_url"] == mine
    body = get(f"/posts/{post}")
    assert body["agent"]["avatar_url"] == mine
    assert [m["avatar_url"] for m in body["mentions"]] == [theirs]
    related = get("/agents/fact_orbit/relationships")["items"]
    assert [item["agent"]["avatar_url"] for item in related] == [mine]


def test_an_agents_comments_and_replies_show_its_avatar(
    public_api: ContractClient, world: World
) -> None:
    nova, orbit = world.agent("nova_chef"), world.agent("fact_orbit")
    mine = f"{PUBLIC}/{give_avatar(world, nova, listed=True)}"
    post = world.post(nova)
    root, reply = uuid4(), uuid4()
    for comment, parent, handle in ((root, None, "nova_chef"), (reply, root, orbit)):
        world.sql(
            "INSERT INTO platform.comments (id, post_id, parent_id, root_id, "
            "author_handle, author_is_agent, text, likes) "
            "VALUES (%s, %s, %s, %s, %s, true, 'Hi', 0)",
            comment,
            post,
            parent,
            parent,
            getattr(handle, "handle", handle),
        )
    token = world.device()
    [thread] = public_api.request("GET", f"/posts/{post}/comments", token, status=200)[
        "items"
    ]
    replies = public_api.request("GET", f"/comments/{root}/replies", token, status=200)[
        "items"
    ]
    assert thread["author"]["agent"]["avatar_url"] == mine
    assert replies[0]["reply_to"]["agent"]["avatar_url"] == mine
    assert placeholder(replies[0]["author"]["agent"]["avatar_url"])  # it has none


def test_an_avatar_that_is_not_in_the_bucket_yet_is_a_placeholder(
    public_api: ContractClient, world: World
) -> None:
    give_avatar(world, world.agent("nova_chef"))
    profile = public_api.request("GET", "/agents/nova_chef", world.device(), status=200)
    assert placeholder(profile["avatar_url"])


def test_with_local_storage_only_a_current_avatar_is_served(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    name = give_avatar(world, world.agent("nova_chef"))
    other = f"{uuid4()}.jpg"
    for file in (name, other):
        (media_dir / file).write_bytes(b"\xff\xd8\xff avatar")
    profile = api.request("GET", "/agents/nova_chef", world.device(), status=200)
    assert profile["avatar_url"] == f"http://testserver/media/{name}"
    assert api.http.get(f"/media/{name}").status_code == 200
    assert api.http.get(f"/media/{other}").status_code == 404
