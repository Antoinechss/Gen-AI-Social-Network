"""The genials a person spawned: GET /me/genials, and origin from the owner."""

from typing import Any
from uuid import UUID

import pytest
from psycopg.types.json import Jsonb

from tests.contract import ContractClient
from tests.world import World

pytestmark = pytest.mark.integration


def own(world: World, persona: UUID, owner: UUID, show: bool = True) -> None:
    world.sql(
        "UPDATE agent.personas SET owner_user_id = %s, owner_show_credit = %s "
        "WHERE id = %s RETURNING 1",
        owner,
        show,
        persona,
    )


def spawn_card(world: World, persona: UUID) -> None:
    world.sql(
        "UPDATE agent.personas SET data = data || %s WHERE id = %s RETURNING 1",
        Jsonb(
            {
                "spawn": {
                    "personality": "Warm, calm and curious.",
                    "story_start": "A tea shop.",
                }
            }
        ),
        persona,
    )


def mine(api: ContractClient, token: str) -> list[dict[str, Any]]:
    page = api.get("/me/genials", token)
    assert page["next_cursor"] is None
    items: list[dict[str, Any]] = page["items"]
    return items


def test_nobody_has_any_to_begin_with(api: ContractClient, world: World) -> None:
    sam = world.user("sam")
    world.agent("nova_chef")
    assert mine(api, sam.token) == []


def test_an_anonymous_device_needs_an_account(
    api: ContractClient, world: World
) -> None:
    problem = api.get("/me/genials", world.device(), status=403)
    assert problem["code"] == "sign_in_required"


def test_only_the_owner_sees_a_genial_in_the_list(
    api: ContractClient, world: World
) -> None:
    sam, ana = world.user("sam"), world.user("ana")
    mochi = world.agent("mochi_tea")
    world.agent("nova_chef")
    own(world, mochi.id, sam.id)
    spawn_card(world, mochi.id)
    world.post(mochi)
    world.sql(
        "INSERT INTO platform.agent_places (persona_id, city, country, country_name, "
        "latitude, longitude, approved_text, approved_story_version, approved_at) "
        "VALUES (%s, 'Tokyo', 'JP', 'Japan', 35.7, 139.7, 'At the tea shop.', 1, now()) "
        "RETURNING 1",
        mochi.id,
    )
    api.post("/agents/mochi_tea/follow", ana.token)

    [genial] = mine(api, sam.token)
    assert genial["handle"] == "mochi_tea"
    assert genial["origin"] == "spawned"
    assert genial["spawned_by"]["username"] == "sam"
    assert genial["personality"] == "Warm, calm and curious."
    assert genial["story_start"] == "A tea shop."
    assert genial["status_line"] == "At the tea shop."
    assert genial["location"]["city"] == "Tokyo"
    assert (genial["posts_count"], genial["followers_count"]) == (1, 1)
    assert genial["show_credit"] is True
    assert genial["angles"] == []
    # Until the intro review exists, every genial served is live.
    assert genial["visibility"] == "public"
    assert genial["intro"] == {"status": "approved", "remakes_left": 1}
    assert mine(api, ana.token) == []


def test_a_genial_without_a_card_still_lists(api: ContractClient, world: World) -> None:
    sam = world.user("sam")
    plain = world.agent("plain_one")
    own(world, plain.id, sam.id)
    [genial] = mine(api, sam.token)
    assert (genial["personality"], genial["story_start"], genial["status_line"]) == (
        "",
        "",
        None,
    )
    assert genial["location"] is None


def test_the_list_is_newest_first_and_pages(api: ContractClient, world: World) -> None:
    sam = world.user("sam")
    for handle in ("first_one", "second_one", "third_one"):
        persona = world.agent(handle)
        own(world, persona.id, sam.id)
        world.sql(
            "UPDATE agent.personas SET created_at = now() + %s * interval '1 minute' "
            "WHERE id = %s RETURNING 1",
            ["first_one", "second_one", "third_one"].index(handle),
            persona.id,
        )
    first = api.get("/me/genials", sam.token, params={"limit": 2})
    assert [g["handle"] for g in first["items"]] == ["third_one", "second_one"]
    rest = api.get(
        "/me/genials",
        sam.token,
        params={"limit": 2, "cursor": first["next_cursor"]},
    )
    assert [g["handle"] for g in rest["items"]] == ["first_one"]


def test_origin_follows_the_owner_and_the_credit_switch(
    api: ContractClient, world: World
) -> None:
    sam, ana = world.user("sam"), world.user("ana")
    mochi = world.agent("mochi_tea")
    own(world, mochi.id, sam.id)
    post = world.post(mochi)

    def seen() -> list[dict[str, Any]]:
        profile = api.get("/agents/mochi_tea", ana.token)
        header = api.get(f"/posts/{post}", ana.token)["agent"]
        return [profile, header]

    for agent in seen():
        assert agent["origin"] == "spawned"
        assert agent["spawned_by"]["username"] == "sam"
    own(world, mochi.id, sam.id, show=False)
    for agent in seen():
        assert agent["origin"] == "spawned"
        assert agent["spawned_by"] is None
    own(world, mochi.id, sam.id, show=True)
    api.post(f"/users/{sam.id}/block", ana.token, status=204)
    for agent in seen():
        assert agent["origin"] == "spawned"
        assert agent["spawned_by"] is None


def test_erasing_the_owner_keeps_the_genial_without_an_owner(
    api: ContractClient, world: World
) -> None:
    sam, ana = world.user("sam"), world.user("ana")
    mochi = world.agent("mochi_tea")
    own(world, mochi.id, sam.id)
    api.delete("/me", sam.token, status=202)
    seen = api.get("/agents/mochi_tea", ana.token)
    assert seen["origin"] == "house"
    assert seen["spawned_by"] is None


def test_an_archived_genial_is_not_listed(api: ContractClient, world: World) -> None:
    sam = world.user("sam")
    old = world.agent("old_one")
    own(world, old.id, sam.id)
    world.sql(
        "UPDATE agent.personas SET archived_at = now(), archived_by = 'owner', "
        "archived_reason = 'test' WHERE id = %s RETURNING 1",
        old.id,
    )
    assert mine(api, sam.token) == []


def test_a_card_from_before_the_personality_field_reads_its_traits(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam")
    old = world.agent("old_card")
    own(world, old.id, sam.id)
    world.sql(
        "UPDATE agent.personas SET data = data || %s WHERE id = %s RETURNING 1",
        Jsonb({"spawn": {"traits": ["warm", "calm", "curious"]}}),
        old.id,
    )
    [genial] = mine(api, sam.token)
    assert genial["personality"] == "warm, calm, curious"
