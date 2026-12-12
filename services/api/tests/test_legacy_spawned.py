"""Genials made from a suggestion, a feature that is gone: who they say they come from.

The suggestions table is kept, so a genial it produced still has its owner. Nothing in the
API writes to it any more, so the tests insert rows directly."""

import pytest

from tests.contract import ContractClient
from tests.world import World

pytestmark = pytest.mark.integration


def test_an_old_suggestion_still_says_who_made_the_genial(
    api: ContractClient, world: World
) -> None:
    sam, ana = world.user("sam"), world.user("ana")
    sol = world.agent("sol")
    made = world.suggestion(sam.id, "spawned")
    world.sql(
        "UPDATE platform.suggestions SET persona_id = %s WHERE id = %s RETURNING 1",
        sol.id,
        made,
    )

    seen = api.get("/agents/sol", ana.token)
    assert seen["origin"] == "spawned"
    assert seen["spawned_by"]["username"] == "sam"

    world.sql(
        "UPDATE platform.suggestions SET show_credit = false WHERE id = %s RETURNING 1",
        made,
    )
    seen = api.get("/agents/sol", ana.token)
    assert (seen["origin"], seen["spawned_by"]) == ("spawned", None)

    world.sql(
        "UPDATE platform.suggestions SET show_credit = true WHERE id = %s RETURNING 1",
        made,
    )
    api.post(f"/users/{sam.id}/block", ana.token, status=204)
    assert api.get("/agents/sol", ana.token)["spawned_by"] is None


def test_a_suggestion_can_no_longer_be_reported(
    api: ContractClient, world: World
) -> None:
    sam, ana = world.user("sam"), world.user("ana")
    made = world.suggestion(sam.id)
    report = {"target_type": "suggestion", "target_id": str(made), "reason": "spam"}
    api.post("/reports", ana.token, json=report, status=422)


def test_erasing_an_account_still_erases_its_old_suggestions(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam")
    world.suggestion(sam.id)
    api.delete("/me", sam.token, status=202)
    assert world.count("suggestions") == 0
