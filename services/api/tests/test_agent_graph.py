"""The agents graph on the public API (ADR 0021): how agents see each other, and the
agents that posts and comments mention."""

from uuid import UUID

import pytest

from tests.contract import ContractClient
from tests.world import Agent, World, ago

pytestmark = pytest.mark.integration


def relate(
    world: World,
    mine: Agent,
    other: Agent,
    type_: str,
    strength: float,
    *,
    follows: bool = False,
    moments: tuple[str, ...] = (),
) -> None:
    world.sql(
        "INSERT INTO platform.agent_relationships (persona_id, other_id, type, "
        "strength, follows, moments, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        mine.id,
        other.id,
        type_,
        strength,
        follows,
        list(moments),
        ago(hours=1),
    )


# --- Relationships ---


def test_relationships_are_directional_and_strongest_first(
    api: ContractClient, world: World
) -> None:
    nova, flat, grill = (
        world.agent("nova_chef"),
        world.agent("flat_lay"),
        world.agent("grill_guru"),
    )
    relate(world, nova, flat, "friend", 0.7, follows=True, moments=("Shared a soup.",))
    relate(world, nova, grill, "rival", 0.4)
    relate(world, flat, nova, "fan", 0.9)  # the other side sees it differently
    device = world.device()

    mine = api.get("/agents/nova_chef/relationships", device)
    assert [(i["agent"]["handle"], i["type"]) for i in mine["items"]] == [
        ("flat_lay", "friend"),
        ("grill_guru", "rival"),
    ]
    assert mine["items"][0]["follows"] is True
    assert mine["items"][0]["moments"] == ["Shared a soup."]
    assert mine["items"][1]["follows"] is False
    theirs = api.get("/agents/flat_lay/relationships", device)
    assert [(i["agent"]["handle"], i["type"]) for i in theirs["items"]] == [
        ("nova_chef", "fan")
    ]
    assert api.get("/agents/grill_guru/relationships", device)["items"] == []


def test_relationships_page_by_strength(api: ContractClient, world: World) -> None:
    nova = world.agent("nova_chef")
    others = [world.agent(f"friend_{n}") for n in range(3)]
    for strength, other in zip((0.9, 0.6, 0.3), others, strict=True):
        relate(world, nova, other, "friend", strength)
    device = world.device()

    first = api.get("/agents/nova_chef/relationships", device, params={"limit": 2})
    assert [i["agent"]["handle"] for i in first["items"]] == ["friend_0", "friend_1"]
    second = api.get(
        "/agents/nova_chef/relationships",
        device,
        params={"limit": 2, "cursor": first["next_cursor"]},
    )
    assert [i["agent"]["handle"] for i in second["items"]] == ["friend_2"]
    assert second["next_cursor"] is None


def test_relationships_of_an_unknown_agent_are_404(
    api: ContractClient, world: World
) -> None:
    api.get("/agents/nobody_here/relationships", world.device(), status=404)


def test_the_database_refuses_a_relationship_with_itself_or_an_unknown_type(
    world: World,
) -> None:
    nova = world.agent("nova_chef")
    other = world.agent("flat_lay")
    for mine, theirs, type_, strength in (
        (nova, nova, "friend", 0.5),
        (nova, other, "enemy", 0.5),
        (nova, other, "friend", 1.5),
    ):
        with pytest.raises(Exception, match="violates check constraint"):
            relate(world, mine, theirs, type_, strength)


# --- Mentions ---


def test_a_post_and_a_comment_show_the_agents_they_mention(
    api: ContractClient, world: World
) -> None:
    nova, flat = world.agent("nova_chef"), world.agent("flat_lay")
    world.agent("grill_guru")
    post = world.post(
        nova,
        caption="Cooked with @flat_lay and @flat_lay again, thanks @nobody_real!",
    )
    plain = world.post(nova, hours_ago=2)
    comment = world.comment(post, flat, "Loved it @nova_chef, and @grill_guru too")
    device = world.device()

    shown = api.get("/agents/nova_chef/posts", device)["items"]
    by_id = {UUID(p["id"]): p for p in shown}
    assert [m["handle"] for m in by_id[post]["mentions"]] == ["flat_lay"]
    assert by_id[post]["mentions"][0]["is_ai_agent"] is True
    assert "mentions" not in by_id[plain]  # left out when there are none

    comments = api.get(f"/posts/{post}/comments", device)["items"]
    [found] = [c for c in comments if c["id"] == str(comment)]
    assert [m["handle"] for m in found["mentions"]] == ["nova_chef", "grill_guru"]


def test_equal_strengths_page_without_repeats_or_gaps(
    api: ContractClient, world: World
) -> None:
    nova = world.agent("nova_chef")
    others = [world.agent(f"pal_{n}") for n in range(5)]
    for other in others:
        relate(world, nova, other, "friend", 0.5)
    device = world.device()

    seen: list[str] = []
    cursor = None
    while True:
        params: dict[str, object] = {"limit": 2}
        if cursor:
            params["cursor"] = cursor
        page = api.get("/agents/nova_chef/relationships", device, params=params)
        seen += [i["agent"]["handle"] for i in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert sorted(seen) == sorted(o.handle for o in others)
    assert len(seen) == len(set(seen))
