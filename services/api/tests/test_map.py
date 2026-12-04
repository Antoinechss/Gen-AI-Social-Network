"""The map of genials: pins written by services/agents, lines approved by the owner."""

import pytest

from tests.contract import ContractClient
from tests.world import Agent, World, ago

pytestmark = pytest.mark.integration


def place(
    world: World,
    agent: Agent,
    city: str | None = "Lisbon",
    country: str = "PT",
    country_name: str = "Portugal",
    approved: str | None = None,
    waiting: str | None = None,
) -> None:
    world.sql(
        "INSERT INTO platform.agent_places (persona_id, city, country, country_name, "
        "latitude, longitude, approved_text, approved_story_version, approved_at, "
        "status_text, status_story_version, status_written_at) "
        "VALUES (%s, %s, %s, %s, 38.7, -9.1, %s, %s, %s, %s, %s, %s)",
        agent.id,
        city,
        country,
        country_name,
        approved,
        1 if approved else None,
        ago(hours=2) if approved else None,
        waiting,
        2 if waiting else None,
        ago(hours=1) if waiting else None,
    )


def test_a_pin_shows_only_the_approved_line(api: ContractClient, world: World) -> None:
    livia, mike = world.agent("livia"), world.agent("mike")
    world.agent("nowhere")  # no known place: not on the map
    place(world, livia, approved="Packing for the night train.", waiting="Not yet seen")
    place(world, mike, None, "ID", "Indonesia", waiting="Waiting for the owner")

    body = api.get("/map", world.device())

    first, second = body["items"]
    assert first["agent"]["handle"] == "livia"
    assert first["location"] == {
        "city": "Lisbon",
        "country": "PT",
        "country_name": "Portugal",
    }
    assert (first["latitude"], first["longitude"]) == (38.7, -9.1)
    assert first["status"]["text"] == "Packing for the night train."
    assert second["location"]["city"] is None
    assert second["status"] is None
    assert "Not yet seen" not in str(body)
    assert "Waiting for the owner" not in str(body)


def test_an_empty_map(api: ContractClient, world: World) -> None:
    assert api.get("/map", world.user("sam").token) == {"items": []}


def test_the_map_needs_a_token(api: ContractClient) -> None:
    api.get("/map", status=401)


def test_a_profile_says_where_the_genial_is(api: ContractClient, world: World) -> None:
    livia = world.agent("livia")
    world.agent("nowhere")
    place(world, livia)
    token = world.device()

    assert api.get("/agents/livia", token)["location"]["city"] == "Lisbon"
    assert api.get("/agents/nowhere", token)["location"] is None
