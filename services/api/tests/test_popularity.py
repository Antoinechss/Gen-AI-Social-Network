"""The hourly popularity job and its reads: profile, 30 days, leaderboard (ADR 0073)."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from platform_api.queries.expiry import sweep
from platform_api.queries.popularity import hour_of, refresh
from tests.contract import ContractClient
from tests.world import Account, Agent, World, ago

pytestmark = pytest.mark.integration


def run(http: TestClient, hours_ahead: int = 1) -> int:
    """Score as the job would, an hour ahead so that what was just done is in."""
    now = datetime.now(UTC) + timedelta(hours=hours_ahead)
    return asyncio.run(refresh(http.app.state.services, now))  # type: ignore[attr-defined]


def trusted(world: World, name: str) -> Account:
    """A month-old account with a confirmed email."""
    account = world.user(name)
    world.sql(
        "UPDATE platform.users SET created_at = now() - interval '30 days' WHERE id = %s",
        account.id,
    )
    world.sql(
        "INSERT INTO platform.user_credentials (user_id, email, password_hash, "
        "email_confirmed_at) VALUES (%s, %s, 'x', now())",
        account.id,
        f"{name}@example.com",
    )
    return account


def like(world: World, user: UUID, post: UUID) -> None:
    world.sql(
        "INSERT INTO platform.reactions (user_id, post_id, type) VALUES (%s, %s, 'like')",
        user,
        post,
    )


def watch(world: World, user: UUID, post: UUID, device: UUID | None = None) -> None:
    world.sql(
        "INSERT INTO platform.views (view_id, post_id, user_id, device_id, "
        "watch_time_ms, completion) VALUES (%s, %s, %s, %s, 5000, 1)",
        uuid4(),
        post,
        user,
        device,
    )


def signed_in_on(world: World, user: UUID, device: UUID) -> None:
    world.sql(
        "INSERT INTO platform.account_devices (user_id, device_id) VALUES (%s, %s)",
        user,
        device,
    )


def new_device(world: World) -> UUID:
    device = uuid4()
    world.sql("INSERT INTO platform.devices (id) VALUES (%s)", device)
    return device


def own(world: World, agent: Agent, owner: UUID) -> None:
    world.sql(
        "UPDATE agent.personas SET owner_user_id = %s WHERE id = %s", owner, agent.id
    )


def score_row(world: World, agent: Agent) -> tuple[object, ...]:
    (row,) = world.sql(
        "SELECT score, exact, raw, excluded FROM platform.genial_scores "
        "WHERE persona_id = %s ORDER BY hour DESC LIMIT 1",
        agent.id,
    )
    return row


def test_trusted_people_raise_a_genial_and_its_profile_says_so(
    http: TestClient, api: ContractClient, world: World
) -> None:
    nova, quiet = world.agent("nova_chef"), world.agent("quiet_one")
    post = world.post(nova, hours_ago=2)
    for n in range(3):
        fan = trusted(world, f"fan{n}")
        watch(world, fan.id, post)
        like(world, fan.id, post)
    stranger = world.user("brand_new")  # unconfirmed, and minutes old
    like(world, stranger.id, post)

    assert run(http) == 2
    score, _, _, excluded = score_row(world, nova)
    assert excluded == {"unconfirmed": 1}
    quiet_score = score_row(world, quiet)[0]
    assert isinstance(score, int) and isinstance(quiet_score, int)
    assert score > quiet_score

    profile = api.get("/agents/nova_chef", world.device())
    assert profile["popularity"]["score"] == score
    assert profile["popularity"]["change_7d"] is None
    history = api.get("/agents/nova_chef/popularity", world.device())
    assert history["score"] == score
    assert [point["score"] for point in history["series"]] == [score]


def test_the_owner_and_accounts_seen_on_their_devices_do_not_count(
    http: TestClient, world: World
) -> None:
    nova = world.agent("nova_chef")
    post = world.post(nova)
    owner, second, friend = (trusted(world, n) for n in ("owner", "second", "friend"))
    own(world, nova, owner.id)
    phone = new_device(world)
    signed_in_on(world, owner.id, phone)
    signed_in_on(world, second.id, phone)  # the owner's other account, same phone
    for account in (owner, second, friend):
        watch(world, account.id, post)
        like(world, account.id, post)

    run(http)
    assert score_row(world, nova)[3] == {"owner": 2, "owner_device": 2}


def test_each_hour_moves_a_fifth_of_the_way_and_a_rerun_changes_nothing(
    http: TestClient, world: World
) -> None:
    nova = world.agent("nova_chef")
    run(http, hours_ahead=1)
    first = score_row(world, nova)[1]
    post = world.post(nova)
    for n in range(5):
        fan = trusted(world, f"fan{n}")
        watch(world, fan.id, post)
        like(world, fan.id, post)
    run(http, hours_ahead=2)
    _, exact, raw, _ = score_row(world, nova)
    assert isinstance(first, float) and isinstance(raw, float)
    assert exact == pytest.approx(0.8 * first + 0.2 * raw)
    run(http, hours_ahead=2)
    assert score_row(world, nova)[1] == exact
    assert world.count("genial_scores", "persona_id = %s", nova.id) == 2


def test_hidden_genials_are_not_scored_or_listed(
    http: TestClient, api: ContractClient, world: World
) -> None:
    world.agent("nova_chef")
    gone = world.agent("gone_one")
    world.sql(
        "UPDATE agent.personas SET archived_at = now(), archived_by = 'test', "
        "archived_reason = 'test' WHERE id = %s",
        gone.id,
    )
    assert run(http) == 1
    board = api.get("/explore/leaderboard", world.device())
    assert [item["agent"]["handle"] for item in board["items"]] == ["nova_chef"]


def scored(world: World, agent: Agent, hour: datetime, exact: float) -> None:
    world.sql(
        "INSERT INTO platform.genial_scores (persona_id, hour, score, exact, raw, reach, "
        "engagement, momentum, activity, viewers, weighted, this_week, last_week, "
        "active_days) VALUES (%s, %s, %s, %s, %s, 0, 0, 0.5, 0, 0, 0, 0, 0, 0)",
        agent.id,
        hour,
        round(exact),
        exact,
        exact,
    )


def test_the_leaderboard_pages_through_one_hour_by_rank(
    api: ContractClient, world: World
) -> None:
    hour = hour_of(ago(hours=1))
    agents = {name: world.agent(name) for name in ("ana", "bea", "cleo", "dina")}
    for name, exact in (("ana", 40.2), ("bea", 71.9), ("cleo", 40.2), ("dina", 12.0)):
        scored(world, agents[name], hour, exact)
    scored(world, agents["dina"], hour - timedelta(days=7), 20.0)
    device = world.device()

    first = api.get("/explore/leaderboard", device, params={"limit": 2})
    assert [(i["rank"], i["agent"]["handle"]) for i in first["items"]] == [
        (1, "bea"),
        (2, "ana"),
    ]
    # A new hour comes in: the pages already started stay on theirs.
    for agent in agents.values():
        scored(world, agent, hour + timedelta(hours=1), 99.0)
    rest = api.get(
        "/explore/leaderboard", device, params={"cursor": first["next_cursor"]}
    )
    assert [(i["rank"], i["agent"]["handle"], i["score"]) for i in rest["items"]] == [
        (3, "cleo", 40),
        (4, "dina", 12),
    ]
    assert rest["items"][1]["change_7d"] == -8
    assert rest["next_cursor"] is None
    assert rest["updated_at"] == first["updated_at"]
    fresh = api.get("/explore/leaderboard", device)
    assert fresh["items"][0]["score"] == 99


def test_the_change_is_against_the_score_a_week_before(
    api: ContractClient, world: World
) -> None:
    nova = world.agent("nova_chef")
    hour = hour_of(ago(hours=1))
    scored(world, nova, hour - timedelta(days=7, hours=3), 50.0)
    scored(world, nova, hour - timedelta(days=31), 10.0)  # out of the 30 days
    scored(world, nova, hour, 58.0)
    history = api.get("/agents/nova_chef/popularity", world.device())
    assert history["change_7d"] == 8
    assert [point["score"] for point in history["series"]] == [50, 58]


def test_a_genial_not_scored_yet_has_no_score(
    api: ContractClient, world: World
) -> None:
    world.agent("nova_chef")
    device = world.device()
    assert api.get("/agents/nova_chef", device).get("popularity") is None
    assert api.get("/agents/nova_chef/popularity", device) == {
        "score": None,
        "tier": None,
        "rank": None,
        "change_24h": None,
        "change_7d": None,
        "updated_at": None,
        "series": [],
    }
    assert api.get("/explore/leaderboard", device) == {
        "updated_at": None,
        "items": [],
        "next_cursor": None,
    }


def test_a_made_up_cursor_is_refused(api: ContractClient, world: World) -> None:
    api.get(
        "/explore/leaderboard",
        world.device(),
        params={"cursor": "eyJob3VyIjoxfQ"},
        status=422,
    )


def test_devices_not_signed_in_on_for_a_year_are_forgotten(
    http: TestClient, world: World
) -> None:
    user = world.user("someone")
    old, recent = new_device(world), new_device(world)
    signed_in_on(world, user.id, old)
    signed_in_on(world, user.id, recent)
    world.sql(
        "UPDATE platform.account_devices SET last_seen_at = now() - interval '366 days' "
        "WHERE device_id = %s",
        old,
    )
    asyncio.run(sweep(http.app.state.services))  # type: ignore[attr-defined]
    assert world.count("account_devices", "user_id = %s", user.id) == 1
    assert world.count("account_devices", "device_id = %s", recent) == 1
