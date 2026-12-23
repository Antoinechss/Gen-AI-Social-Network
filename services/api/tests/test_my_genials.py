"""The genials a person spawned: GET /me/genials, and origin from the owner."""

from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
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


def test_erasing_the_owner_erases_the_genial(api: ContractClient, world: World) -> None:
    """It used to stay without an owner; now it goes with the account (ADR 0075,
    test_genial_deletion.py)."""
    sam, ana = world.user("sam"), world.user("ana")
    mochi = world.agent("mochi_tea")
    own(world, mochi.id, sam.id)
    api.delete("/me", sam.token, status=202)
    api.get("/agents/mochi_tea", ana.token, status=404)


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


# --- The whole pictures (handoff of 2026-12-15) ---


def pictures(world: World, persona: UUID, media_dir: Path) -> list[str]:
    """The genial's look, then its angles, as the import leaves them (private files)."""
    names = [f"{uuid4()}.png" for _ in range(4)]
    for position, (label, name) in enumerate(
        zip(("Front", "Full length", "Side", "Back"), names, strict=True)
    ):
        (media_dir / name).write_bytes(b"png" + label.encode())
        world.sql(
            "INSERT INTO platform.genial_pictures (persona_id, position, label, media_uri) "
            "VALUES (%s, %s, %s, %s) RETURNING 1",
            persona,
            position,
            label,
            f"media://{name}",
        )
    return names


def test_the_owner_sees_the_whole_pictures_before_the_intro_is_approved(
    api: ContractClient, world: World, media_dir: Path, http: TestClient
) -> None:
    sam, ana = world.user("sam"), world.user("ana")
    mochi = world.agent("mochi_tea")
    own(world, mochi.id, sam.id)
    names = pictures(world, mochi.id, media_dir)
    world.sql(
        "UPDATE agent.personas SET published_at = NULL WHERE id = %s RETURNING 1",
        mochi.id,
    )

    [genial] = mine(api, sam.token)
    assert genial["visibility"] == "hidden"  # the intro is not approved yet
    assert [a["name"] for a in genial["angles"]] == [
        "Front",
        "Full length",
        "Side",
        "Back",
    ]
    for angle, name in zip(genial["angles"], names, strict=True):
        assert name in angle["image_url"] and "/media/spawn/" in angle["image_url"]
        shown = http.get(
            angle["image_url"].removeprefix("http://testserver")
        )  # no token
        assert (
            shown.status_code == 200
            and shown.headers["cache-control"] == "private, no-store"
        )
    # A link for another file, or a changed one, shows nothing.
    assert (
        http.get(
            genial["angles"][0]["image_url"].removeprefix("http://testserver") + "x"
        ).status_code
        == 404
    )
    # Only the owner has them: nobody else lists the genial at all.
    assert mine(api, ana.token) == []


def test_a_genial_without_pictures_still_lists_with_none(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam")
    plain = world.agent("plain_one")
    own(world, plain.id, sam.id)
    [genial] = mine(api, sam.token)
    assert genial["angles"] == []


def test_the_pictures_of_each_genial_are_its_own(
    api: ContractClient, world: World, media_dir: Path
) -> None:
    sam = world.user("sam")
    first, second = world.agent("first_one"), world.agent("second_one")
    for persona in (first, second):
        own(world, persona.id, sam.id)
    one = pictures(world, first.id, media_dir)
    two = pictures(world, second.id, media_dir)
    by_handle = {g["handle"]: g for g in mine(api, sam.token)}
    assert one[0] in by_handle["first_one"]["angles"][0]["image_url"]
    assert two[0] in by_handle["second_one"]["angles"][0]["image_url"]
    assert one[0] not in by_handle["second_one"]["angles"][0]["image_url"]


def test_the_public_profile_has_a_whole_picture_only_once_it_is_public(
    api: ContractClient, world: World
) -> None:
    sam, ana = world.user("sam"), world.user("ana")
    mochi = world.agent("mochi_tea")
    own(world, mochi.id, sam.id)
    avatar, picture = f"{uuid4()}.jpg", f"{uuid4()}.jpg"
    world.sql(
        "INSERT INTO platform.agent_avatars (persona_id, name, picture_name) VALUES (%s, %s, %s) "
        "RETURNING 1",
        mochi.id,
        avatar,
        picture,
    )
    profile = api.get("/agents/mochi_tea", ana.token)
    # Local storage serves the files itself: the picture is its own file, not the avatar.
    assert profile["picture_url"].endswith(f"/media/{picture}")
    assert profile["avatar_url"].endswith(f"/media/{avatar}")
    # An older genial has none: the app falls back to the square avatar.
    older = world.agent("older_one")
    world.sql(
        "INSERT INTO platform.agent_avatars (persona_id, name) VALUES (%s, %s) RETURNING 1",
        older.id,
        f"{uuid4()}.jpg",
    )
    assert api.get("/agents/older_one", ana.token)["picture_url"] is None
    assert api.get("/agents/nova_chef_nobody", ana.token, status=404)
