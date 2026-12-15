"""Who may spawn (ADR 0048): redeeming a tester code, the one-genial allowance that a failed
spawn gives back, and the gate in front of the paid judge."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from platform_api.app import create_app
from platform_api.moderation.fake import FakeClassifier
from platform_api.settings import Settings
from tests.contract import ContractClient
from tests.db import sql
from tests.test_spawn import FORM
from tests.world import World

pytestmark = pytest.mark.integration

CODE = "GNL-7KQ2-X9D4"


@pytest.fixture
def judge() -> FakeClassifier:
    return FakeClassifier()


@pytest.fixture
def http(settings: Settings, judge: FakeClassifier) -> Iterator[TestClient]:
    with TestClient(create_app(settings, classifier=judge)) as client:
        yield client


@pytest.fixture(autouse=True)
def switched_on(db: str) -> None:
    sql(
        db,
        "INSERT INTO platform.switches (name, enabled, reason) "
        "VALUES ('spawns', true, 'tests')",
    )


def code(world: World, text: str = CODE, *, revoked: bool = False) -> None:
    world.sql(
        "INSERT INTO platform.spawner_codes (id, code, created_by, revoked_at, revoked_by) "
        "VALUES (gen_random_uuid(), %s, 'owner', %s, %s)",
        text,
        "now()" if revoked else None,
        "owner" if revoked else None,
    )


def redeem(
    api: ContractClient, token: str, text: str = CODE, status: int = 200
) -> object:
    return api.post("/me/spawner-code", token, json={"code": text}, status=status)


def test_a_watcher_is_not_a_spawner(api: ContractClient, world: World) -> None:
    sam = world.user("sam")
    me = api.get("/me", sam.token)
    assert (me["is_spawner"], me["spawns_left"]) == (False, 0)
    assert api.get("/me", world.spawner("ana").token)["spawns_left"] == 1


def test_a_code_unlocks_one_genial_for_one_person(
    api: ContractClient, world: World
) -> None:
    code(world)
    sam, ana = world.user("sam"), world.user("ana")
    me = redeem(
        api, sam.token, " gnl 7kq2-x9d4 "
    )  # case, spaces and dashes don't matter
    assert isinstance(me, dict)
    assert (me["is_spawner"], me["spawns_left"], me["username"]) == (True, 1, "sam")
    assert world.sql("SELECT redeemed_by FROM platform.spawner_codes") == [(sam.id,)]
    assert world.sql("SELECT source FROM platform.spawners") == [("code",)]

    used = redeem(api, ana.token, status=409)
    assert isinstance(used, dict) and used["code"] == "spawner_code_used"
    assert api.get("/me", ana.token)["is_spawner"] is False


def test_a_spawner_keeps_a_second_code_unused(
    api: ContractClient, world: World
) -> None:
    code(world)
    sam = world.spawner("sam")
    problem = redeem(api, sam.token, status=409)
    assert isinstance(problem, dict) and problem["code"] == "already_spawner"
    assert world.count("spawner_codes", "redeemed_by IS NULL") == 1


@pytest.mark.parametrize(
    ("text", "expected"),
    [("GNL-AAAA-BBBB", "spawner_code_invalid"), ("nonsense", "spawner_code_invalid")],
)
def test_a_wrong_code_is_one_answer(
    api: ContractClient, world: World, text: str, expected: str
) -> None:
    code(world)
    problem = redeem(api, world.user("sam").token, text, status=422)
    assert isinstance(problem, dict)
    assert problem["code"] == expected
    assert problem["errors"][0]["pointer"] == "/code"


def test_a_revoked_code_does_not_work(api: ContractClient, world: World) -> None:
    code(world, revoked=True)
    sam = world.user("sam")
    problem = redeem(api, sam.token, status=422)
    assert isinstance(problem, dict) and problem["code"] == "spawner_code_revoked"
    assert api.get("/me", sam.token)["is_spawner"] is False


def test_a_visitor_cannot_redeem(api: ContractClient, world: World) -> None:
    code(world)
    problem = redeem(api, world.device(), status=403)
    assert isinstance(problem, dict) and problem["code"] == "sign_in_required"


def test_guessing_stops_after_five_wrong_tries_an_hour(
    api: ContractClient, world: World
) -> None:
    code(world)
    sam, ana = world.user("sam"), world.user("ana")
    for n in range(5):
        redeem(api, sam.token, f"GNL-AAAA-BBB{n}", status=422)
    for _ in range(2):  # even the right code waits now, and tries are not counted again
        assert redeem(api, sam.token, status=429)
    assert world.count("spawner_code_attempts", "NOT ok") == 5
    redeem(api, ana.token)  # someone else is not affected

    world.sql(
        "UPDATE platform.spawner_code_attempts SET created_at = now() - interval '61 minutes'"
    )
    assert api.get("/me", sam.token)["is_spawner"] is False
    code(world, "GNL-2222-3333")
    assert redeem(api, sam.token, "GNL-2222-3333")


def test_the_gate_answers_before_the_judge_is_paid(
    api: ContractClient, world: World, judge: FakeClassifier
) -> None:
    problem = api.post("/spawn/genials", world.user("sam").token, json=FORM, status=403)
    assert problem["code"] == "spawner_code_required"
    assert judge.calls == [] and world.count("spawn_attempts") == 0


def test_the_genial_is_used_and_given_back(api: ContractClient, world: World) -> None:
    sam = world.spawner("sam")
    spawn = api.post("/spawn/genials", sam.token, json=FORM, status=202)
    assert api.get("/me", sam.token)["spawns_left"] == 0
    for ticket, left in (("consumed", 0), ("refunded", 1), ("released", 1)):
        world.sql(
            "UPDATE platform.spawns SET ticket = %s, status = 'spawned', step = NULL, "
            "queued_phase = NULL WHERE id = %s",
            ticket,
            spawn["id"],
        )
        assert api.get("/me", sam.token)["spawns_left"] == left

    world.sql("UPDATE platform.spawns SET ticket = 'consumed'")
    problem = api.post("/spawn/genials", sam.token, json=FORM, status=403)
    assert problem["code"] == "spawn_limit_reached"
    world.sql("UPDATE platform.spawners SET bonus = 1")  # the owner grants one more
    api.post("/spawn/genials", sam.token, json=FORM, status=202)


def test_a_spawn_in_progress_is_still_active_not_a_limit(
    api: ContractClient, world: World
) -> None:
    sam = world.spawner("sam")
    api.post("/spawn/genials", sam.token, json=FORM, status=202)
    problem = api.post("/spawn/genials", sam.token, json=FORM, status=409)
    assert problem["code"] == "active_spawn"


def test_erasing_the_account_takes_the_spawner_rows_but_not_the_code(
    api: ContractClient, world: World
) -> None:
    code(world)
    sam = world.user("sam")
    redeem(api, sam.token)
    api.delete("/me", sam.token, status=202)
    world.sql("DELETE FROM platform.users WHERE id = %s RETURNING 1", sam.id)
    assert world.count("spawners") == world.count("spawner_code_attempts") == 0
    assert world.sql(
        "SELECT redeemed_by IS NULL, redeemed_at IS NOT NULL FROM platform.spawner_codes"
    ) == [(True, True)]
