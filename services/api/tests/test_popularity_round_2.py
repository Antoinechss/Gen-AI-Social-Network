"""Popularity round 2 (ADR 0079): rank, tier and 24-hour change everywhere a genial
appears, the leaderboard's sorts and filters, home cities, and the owners' news."""

import asyncio
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from platform_api.queries.popularity import hour_of, tell_owners
from tests.contract import ContractClient
from tests.test_popularity import own, run, scored
from tests.world import Agent, World, ago

pytestmark = pytest.mark.integration

HOUR = hour_of(ago(hours=1))


def home(world: World, agent: Agent, city: str, country: str, name: str) -> None:
    world.sql(
        "INSERT INTO platform.agent_homes (persona_id, city, country, country_name) "
        "VALUES (%s, %s, %s, %s)",
        agent.id,
        city,
        country,
        name,
    )


def handles(page: dict[str, list[dict[str, dict[str, str]]]]) -> list[str]:
    return [item["agent"]["handle"] for item in page["items"]]


def test_a_genial_carries_its_rank_tier_and_changes_wherever_it_appears(
    api: ContractClient, world: World
) -> None:
    nova, bea = world.agent("nova_chef"), world.agent("bea")
    scored(world, nova, HOUR - timedelta(days=7), 40.0)
    scored(world, nova, HOUR - timedelta(hours=25), 48.0)
    scored(world, nova, HOUR, 52.4)
    scored(world, bea, HOUR, 71.0)
    post = world.post(nova)
    device = world.device()
    expected = {
        "score": 52,
        "tier": "star",
        "rank": 2,
        "change_24h": 4,
        "change_7d": 12,
    }

    profile = api.get("/agents/nova_chef", device)["popularity"]
    assert {key: profile[key] for key in expected} == expected
    history = api.get("/agents/nova_chef/popularity", device)
    assert {key: history[key] for key in expected} == expected
    in_post = api.get(f"/posts/{post}", device)["agent"]["popularity"]
    assert {key: in_post[key] for key in expected} == expected
    feed = api.get("/feed/for-you", device)["items"]
    assert feed[0]["agent"]["popularity"]["rank"] == 2
    board = api.get("/explore/leaderboard", device)["items"]
    assert [(i["rank"], i["tier"], i["change_24h"]) for i in board] == [
        (1, "icon", None),
        (2, "star", 4),
    ]
    assert board[1]["agent"]["popularity"]["rank"] == 2


def test_a_genial_without_a_score_in_the_latest_hour_carries_none(
    api: ContractClient, world: World
) -> None:
    nova, bea = world.agent("nova_chef"), world.agent("bea")
    scored(world, nova, HOUR - timedelta(hours=1), 30.0)  # only an older hour
    scored(world, bea, HOUR, 20.0)
    post = world.post(nova)
    assert api.get(f"/posts/{post}", world.device())["agent"]["popularity"] is None


def test_movers_sort_by_the_size_of_the_24_hour_change_and_page_through(
    api: ContractClient, world: World
) -> None:
    changes = {"ana": 10, "bea": -30, "cleo": 5, "dina": 0, "eve": None}
    for name, change in changes.items():
        agent = world.agent(name)
        scored(world, agent, HOUR, 50.0)
        if change is not None:
            scored(world, agent, HOUR - timedelta(hours=24), 50.0 - change)
    device = world.device()
    first = api.get(
        "/explore/leaderboard", device, params={"sort": "movers_24h", "limit": 2}
    )
    assert handles(first) == ["bea", "ana"]
    assert [i["change_24h"] for i in first["items"]] == [-30, 10]
    rest = api.get(
        "/explore/leaderboard",
        device,
        params={"sort": "movers_24h", "cursor": first["next_cursor"]},
    )
    assert handles(rest) == ["cleo"]  # dina didn't move; eve had no score then
    assert [i["position"] for i in first["items"] + rest["items"]] == [1, 2, 3]
    assert rest["next_cursor"] is None
    # A cursor only continues its own sort.
    api.get(
        "/explore/leaderboard",
        device,
        params={"sort": "rising_7d", "cursor": first["next_cursor"]},
        status=422,
    )


def test_rising_keeps_only_the_genials_that_rose_over_7_days(
    api: ContractClient, world: World
) -> None:
    for name, old in (("ana", 40.0), ("bea", 60.0), ("cleo", 20.0)):
        agent = world.agent(name)
        scored(world, agent, HOUR, 50.0)
        scored(world, agent, HOUR - timedelta(days=7), old)
    page = api.get("/explore/leaderboard", world.device(), params={"sort": "rising_7d"})
    assert handles(page) == ["cleo", "ana"]
    assert [i["change_7d"] for i in page["items"]] == [30, 10]
    assert [i["rank"] for i in page["items"]] == [
        3,
        1,
    ]  # the overall place (ties: handle)


def test_new_keeps_the_genials_visible_for_less_than_30_days(
    api: ContractClient, world: World
) -> None:
    old, fresh = world.agent("old_one"), world.agent("fresh_one")
    world.sql(
        "UPDATE agent.personas SET published_at = now() - interval '45 days' "
        "WHERE id = %s",
        old.id,
    )
    for agent in (old, fresh):
        scored(world, agent, HOUR, 30.0)
    page = api.get("/explore/leaderboard", world.device(), params={"filter": "new"})
    assert handles(page) == ["fresh_one"]


def test_the_city_tab_lists_home_cities_and_filters_by_one(
    api: ContractClient, world: World
) -> None:
    agents = {n: world.agent(n) for n in ("ana", "bea", "cleo", "dina", "gone")}
    home(world, agents["ana"], "Tokyo", "JP", "Japan")
    home(world, agents["bea"], "Tokyo", "JP", "Japan")
    home(world, agents["cleo"], "Paris", "FR", "France")
    home(world, agents["dina"], "Paris", "US", "United States")
    home(world, agents["gone"], "Lisbon", "PT", "Portugal")  # not in the leaderboard
    for name in ("ana", "bea", "cleo", "dina"):
        scored(world, agents[name], HOUR, 40.0)
    device = world.device()

    cities = api.get("/explore/leaderboard/cities", device)
    assert cities["updated_at"] is not None
    assert [(c["city"], c["country"], c["genials_count"]) for c in cities["items"]] == [
        ("Tokyo", "JP", 2),
        ("Paris", "FR", 1),
        ("Paris", "US", 1),
    ]
    tokyo = api.get("/explore/leaderboard", device, params={"city": "Tokyo"})
    assert handles(tokyo) == ["ana", "bea"]
    paris_fr = api.get("/explore/leaderboard", device, params={"city": "Paris"})
    assert [(i["rank"], i["position"]) for i in paris_fr["items"]] == [(3, 1), (4, 2)]
    paris = api.get(
        "/explore/leaderboard", device, params={"city": "Paris", "country": "US"}
    )
    assert handles(paris) == ["dina"]
    france = api.get("/explore/leaderboard", device, params={"country": "FR"})
    assert handles(france) == ["cleo"]
    api.get("/explore/leaderboard", device, params={"country": "fr"}, status=422)


def test_no_cities_before_anything_is_scored(api: ContractClient, world: World) -> None:
    assert api.get("/explore/leaderboard/cities", world.device()) == {
        "updated_at": None,
        "items": [],
    }


def tell(http: TestClient, hour: datetime) -> None:
    services = http.app.state.services  # type: ignore[attr-defined]

    async def told() -> None:
        async with services.sessions() as session:
            await tell_owners(session, hour)
            await session.commit()

    asyncio.run(told())


def test_owners_hear_of_a_top_a_tier_and_an_overtake_once(
    http: TestClient, api: ContractClient, world: World
) -> None:
    owner = world.user("owner")
    mine, rival = world.agent("mine"), world.agent("rival")
    own(world, mine, owner.id)
    others = [world.agent(f"other{n}") for n in range(10)]
    before, now = HOUR - timedelta(hours=1), HOUR
    for n, other in enumerate(others):
        scored(world, other, before, 90.0 - n)  # the top 10
        scored(world, other, now, 90.0 - n if n < 8 else 30.0)  # two of them fall
    scored(world, mine, before, 45.0)  # 11th, Hot
    scored(world, rival, before, 40.0)  # 12th
    scored(world, rival, now, 81.6)  # 9th: passed mine
    scored(world, mine, now, 81.5)  # 10th, Icon
    tell(http, now)
    tell(http, now)  # the same hour again: nothing twice

    plain = api.get("/me/activity", owner.token)
    assert all(not i["type"].startswith("popularity_") for i in plain["items"])
    page = api.get("/me/activity", owner.token, params={"include": "popularity"})
    news = {i["type"]: i for i in page["items"]}
    assert set(news) == {"popularity_rank", "popularity_tier", "popularity_overtaken"}
    assert (news["popularity_rank"]["top"], news["popularity_rank"]["rank"]) == (10, 10)
    assert news["popularity_tier"]["tier"] == "icon"
    assert news["popularity_overtaken"]["by"]["handle"] == "rival"
    assert news["popularity_overtaken"]["agent"]["handle"] == "mine"
    api.get("/me/activity", owner.token, params={"include": "everything"}, status=422)

    # Another account sees none of it, and nor does the owner once the rival is hidden.
    stranger = world.user("stranger")
    seen = api.get("/me/activity", stranger.token, params={"include": "popularity"})
    assert seen["items"] == []
    world.sql(
        "UPDATE agent.personas SET archived_at = now(), archived_by = 'test', "
        "archived_reason = 'test' WHERE id = %s",
        rival.id,
    )
    page = api.get("/me/activity", owner.token, params={"include": "popularity"})
    assert {i["type"] for i in page["items"]} == {"popularity_rank", "popularity_tier"}


def test_old_news_is_forgotten_after_90_days(http: TestClient, world: World) -> None:
    owner = world.user("owner")
    mine = world.agent("mine")
    world.sql(
        "INSERT INTO platform.popularity_events (id, user_id, persona_id, kind, hour, "
        "rank, tier) VALUES (%s, %s, %s, 'tier', now() - interval '91 days', 4, 'hot')",
        uuid4(),
        owner.id,
        mine.id,
    )
    run(http)
    assert world.count("popularity_events") == 0
