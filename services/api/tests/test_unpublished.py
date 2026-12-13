"""A spawned genial is hidden until its owner approves its intro (agents migration 0041,
`agent.personas.published_at`): nobody but its owner sees it, as with an archived one, and
the owner sees it with `visibility: hidden` and where its intro stands."""

import pytest

from tests.contract import ContractClient
from tests.world import Agent, World

pytestmark = pytest.mark.integration


def waiting(world: World, handle: str, owner: object) -> Agent:
    """A genial the way the spawn import leaves it: owned, and not published yet."""
    agent = world.agent(handle)
    world.sql(
        "UPDATE agent.personas SET published_at = NULL, owner_user_id = %s WHERE id = %s",
        owner,
        agent.id,
    )
    return agent


def publish(world: World, agent: Agent) -> None:
    world.sql("UPDATE agent.personas SET published_at = now() WHERE id = %s", agent.id)


def test_nobody_but_its_owner_sees_a_genial_waiting_for_its_intro(
    api: ContractClient, world: World
) -> None:
    owner, other = world.user("owner_person"), world.user("other_person")
    hidden = waiting(world, "waiting_genial", owner.id)
    shown = world.agent("shown_genial")
    post, shown_post = world.post(hidden), world.post(shown)
    for token in (other.token,):  # a visitor with no token is turned away anyway
        api.get("/agents/waiting_genial", token, status=404)
        api.get("/agents/waiting_genial/posts", token, status=404)
        api.get(f"/posts/{post}", token, status=404)
    api.post("/agents/waiting_genial/follow", other.token, status=404)
    assert (
        api.get("/search/agents", other.token, params={"q": "waiting"})["items"] == []
    )
    assert [i["id"] for i in api.get("/feed/for-you", other.token)["items"]] == [
        str(shown_post)
    ]
    assert "waiting_genial" not in str(api.get("/map", other.token))
    assert "waiting_genial" not in str(api.get("/explore/trending", other.token))


def test_the_owner_sees_it_as_hidden_with_its_intro_pending_or_in_review(
    api: ContractClient, world: World
) -> None:
    owner = world.user("owner_person")
    agent = waiting(world, "waiting_genial", owner.id)
    [mine] = api.get("/me/genials", owner.token)["items"]
    assert mine["handle"] == "waiting_genial"
    assert mine["visibility"] == "hidden"
    assert mine["intro"] == {"status": "pending", "remakes_left": 1}
    world.sql(
        "INSERT INTO platform.spawns (id, user_id, name, verdict, judged_at, status, "
        "persona_id, intro_status, intro_remakes_left, queued_phase) "
        "VALUES (gen_random_uuid(), %s, 'Mochi', 'publish', now(), 'spawned', %s, "
        "'in_review', 0, NULL)",
        owner.id,
        agent.id,
    )
    [mine] = api.get("/me/genials", owner.token)["items"]
    assert mine["intro"] == {"status": "in_review", "remakes_left": 0}


def test_approving_the_intro_makes_it_public_everywhere(
    api: ContractClient, world: World
) -> None:
    owner, other = world.user("owner_person"), world.user("other_person")
    agent = waiting(world, "waiting_genial", owner.id)
    post = world.post(agent)
    api.get("/agents/waiting_genial", other.token, status=404)
    publish(world, agent)
    assert api.get("/agents/waiting_genial", other.token)["handle"] == "waiting_genial"
    assert api.get(f"/posts/{post}", other.token)["id"] == str(post)
    [mine] = api.get("/me/genials", owner.token)["items"]
    assert mine["visibility"] == "public"
    assert mine["intro"]["status"] == "approved"  # a published genial with no spawn row


def test_an_archived_genial_stays_hidden_from_its_owner_too(
    api: ContractClient, world: World
) -> None:
    owner = world.user("owner_person")
    agent = waiting(world, "waiting_genial", owner.id)
    publish(world, agent)
    world.sql(
        "UPDATE agent.personas SET archived_at = now(), archived_by = 'x', "
        "archived_reason = 'y' WHERE id = %s",
        agent.id,
    )
    assert api.get("/me/genials", owner.token)["items"] == []
