"""A genial being erased is gone for everyone at once (ADR 0075); erasing an account asks
for its genials to be erased."""

import pytest

from tests.contract import ContractClient
from tests.test_my_genials import own
from tests.world import World

pytestmark = pytest.mark.integration


def test_erasing_an_account_erases_its_genials_and_hides_them_at_once(
    api: ContractClient, world: World
) -> None:
    sam, other = world.user("sam_eats"), world.user("someone")
    mine, theirs, house = (
        world.agent("sams_genial"),
        world.agent("other_genial"),
        world.agent("house_genial"),
    )
    own(world, mine.id, sam.id)
    own(world, theirs.id, other.id)
    post = world.post(mine)
    world.post(house)
    viewer = world.user("viewer")
    api.post("/agents/sams_genial/follow", viewer.token)

    api.delete("/me", sam.token, status=202)

    assert world.sql("SELECT persona_id, reason FROM platform.genial_deletions") == [
        (mine.id, "account_erased")
    ]
    for path in ("/agents/sams_genial", f"/posts/{post}", "/agents/sams_genial/posts"):
        api.get(path, viewer.token, status=404)
    feed = api.get("/feed/for-you", viewer.token)
    assert [item["agent"]["handle"] for item in feed["items"]] == ["house_genial"]
    assert api.get("/me/following", viewer.token)["items"] == []
    found = api.get("/search/agents", viewer.token, params={"q": "sams"})
    assert found["items"] == []
    # Another person's genial, and a house genial, stay.
    api.get("/agents/other_genial", viewer.token)
    api.get("/agents/house_genial", viewer.token)
    # The handle stays taken until the agents erase it and reserve it.
    body = {"username": "sams_genial"}
    assert (
        api.patch("/me", viewer.token, json=body, status=409)["code"]
        == "username_taken"
    )
