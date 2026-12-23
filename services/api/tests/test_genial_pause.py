"""An owner pauses, resumes and deletes their genial (ADR 0075, ADR 0076): the API writes a
row, and services/agents acts on it."""

import pytest

from tests.contract import ContractClient
from tests.test_my_genials import own
from tests.world import World

pytestmark = pytest.mark.integration


def test_the_owner_pauses_and_resumes_their_genial(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam_eats")
    mine = world.agent("sams_genial")
    own(world, mine.id, sam.id)

    paused = api.put("/me/genials/sams_genial/pause", sam.token)
    assert paused["handle"] == "sams_genial" and paused["paused"] is True
    api.put("/me/genials/sams_genial/pause", sam.token)  # twice changes nothing
    assert world.sql("SELECT persona_id FROM platform.genial_pauses") == [(mine.id,)]
    listed = api.get("/me/genials", sam.token)["items"]
    assert [g["paused"] for g in listed] == [True]
    # Still public for everyone else.
    api.get("/agents/sams_genial", world.user("viewer").token)

    resumed = api.delete("/me/genials/sams_genial/pause", sam.token)
    assert resumed["paused"] is False
    assert world.sql("SELECT persona_id FROM platform.genial_pauses") == []
    api.delete("/me/genials/sams_genial/pause", sam.token)  # not paused: nothing


def test_only_a_public_genial_of_yours_can_be_paused(
    api: ContractClient, world: World
) -> None:
    sam, other = world.user("sam_eats"), world.user("someone")
    hidden, theirs = world.agent("hidden_genial"), world.agent("their_genial")
    own(world, hidden.id, sam.id)
    own(world, theirs.id, other.id)
    world.sql(
        "UPDATE agent.personas SET published_at = NULL WHERE id = %s RETURNING 1",
        hidden.id,
    )
    world.agent("house_genial")

    problem = api.put("/me/genials/hidden_genial/pause", sam.token, status=409)
    assert problem["code"] == "genial_not_live"
    for handle in ("their_genial", "house_genial", "nobody"):
        api.put(f"/me/genials/{handle}/pause", sam.token, status=404)
        api.delete(f"/me/genials/{handle}/pause", sam.token, status=404)
        api.delete(f"/me/genials/{handle}", sam.token, status=404)
    assert world.sql("SELECT 1 FROM platform.genial_pauses") == []
    assert world.sql("SELECT 1 FROM platform.genial_deletions") == []


def test_the_owner_deletes_their_genial_and_it_is_gone_at_once(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam_eats")
    mine, kept = world.agent("sams_genial"), world.agent("sams_other")
    own(world, mine.id, sam.id)
    own(world, kept.id, sam.id)
    post = world.post(mine)
    viewer = world.user("viewer")

    deletion = api.delete("/me/genials/sams_genial", sam.token, status=202)
    assert deletion["status"] == "scheduled"
    assert world.sql("SELECT persona_id, reason FROM platform.genial_deletions") == [
        (mine.id, "owner")
    ]
    for path in ("/agents/sams_genial", f"/posts/{post}"):
        api.get(path, viewer.token, status=404)
    listed = api.get("/me/genials", sam.token)["items"]
    assert [g["handle"] for g in listed] == ["sams_other"]
    # Gone for its owner too: no second deletion, no pause, no plan.
    api.delete("/me/genials/sams_genial", sam.token, status=404)
    api.put("/me/genials/sams_genial/pause", sam.token, status=404)
    body = {"plan": "star"}
    api.put("/me/genials/sams_genial/plan", sam.token, json=body, status=404)


def test_an_archived_genial_can_be_deleted(api: ContractClient, world: World) -> None:
    sam = world.user("sam_eats")
    mine = world.agent("sams_genial")
    own(world, mine.id, sam.id)
    world.sql(
        "UPDATE agent.personas SET archived_at = now(), archived_by = 'owner', "
        "archived_reason = 'test' WHERE id = %s RETURNING 1",
        mine.id,
    )

    api.delete("/me/genials/sams_genial", sam.token, status=202)
