"""AI consent (contract 0.31.0): the dated history behind `GET /me`, and the 18+ box."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from platform_api.app import create_app
from platform_api.rate_limit import LIMITS
from platform_api.settings import Settings
from tests.contract import ContractClient
from tests.test_auth import access, signup_body
from tests.world import Account, World

pytestmark = pytest.mark.integration

PATH = "/me/ai-consent"


def history(world: World) -> list[tuple[Any, ...]]:
    return world.sql(
        "SELECT version, given FROM platform.ai_consent_events ORDER BY created_at"
    )


def held(api: ContractClient, who: Account) -> Any:
    return api.get("/me", who.token)["ai_consent"]


def test_agreeing_is_dated_and_the_same_version_keeps_its_date(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam")
    assert held(api, sam) is None

    given = api.put(PATH, sam.token, json={"version": 1})
    assert given["version"] == 1
    age = datetime.now(UTC) - datetime.fromisoformat(given["agreed_at"])
    assert timedelta(0) <= age < timedelta(minutes=1)
    assert held(api, sam) == given
    assert api.put(PATH, sam.token, json={"version": 1}) == given
    assert history(world) == [(1, True)]


def test_a_new_version_takes_over_and_withdrawing_keeps_the_history(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam")
    api.put(PATH, sam.token, json={"version": 1})
    second = api.put(PATH, sam.token, json={"version": 2})
    assert held(api, sam) == second

    api.delete(PATH, sam.token, status=204)
    assert held(api, sam) is None
    api.delete(PATH, sam.token, status=204)  # nothing to withdraw: nothing written
    again = api.put(PATH, sam.token, json={"version": 2})
    assert again["agreed_at"] > second["agreed_at"]  # agreed anew
    assert history(world) == [(1, True), (2, True), (2, False), (2, True)]


def test_each_person_has_their_own_and_it_goes_with_the_account(
    api: ContractClient, world: World
) -> None:
    sam, ana = world.user("sam"), world.user("ana")
    api.put(PATH, sam.token, json={"version": 1})
    assert held(api, ana) is None
    api.put(PATH, ana.token, json={"version": 1})

    api.delete("/me", sam.token, status=202)
    assert world.sql("SELECT user_id FROM platform.ai_consent_events") == [(ana.id,)]


def test_a_banned_account_may_withdraw_but_not_agree(
    api: ContractClient, world: World
) -> None:
    sam = world.user("sam")
    api.put(PATH, sam.token, json={"version": 1})
    world.restriction(sam.id)
    problem = api.put(PATH, sam.token, json={"version": 2}, status=403)
    assert problem["code"] == "account_banned"
    api.delete(PATH, sam.token, status=204)
    assert held(api, sam) is None


def test_only_an_account_agrees(api: ContractClient, world: World) -> None:
    device = world.device()
    for problem in (
        api.put(PATH, device, json={"version": 1}, status=403),
        api.delete(PATH, device, status=403),
    ):
        assert problem["code"] == "sign_in_required"


@pytest.mark.parametrize("version", [0, 1001, "1", True, None])
def test_the_version_is_a_small_whole_number(
    api: ContractClient, world: World, version: object
) -> None:
    api.put(PATH, world.user("sam").token, json={"version": version}, status=422)


def test_changes_are_limited_so_that_the_history_stays_small(
    settings: Settings, world: World
) -> None:
    sam = world.user("sam")
    limited = settings.model_copy(update={"rate_limits": True})
    with TestClient(create_app(limited)) as http:
        api = ContractClient(http)
        for _ in range(5):
            api.put(PATH, sam.token, json={"version": 1})
            api.delete(PATH, sam.token, status=204)
        api.put(PATH, sam.token, json={"version": 1}, status=429)
    assert len(history(world)) == LIMITS["ai_consent"]


def confirmed_at(world: World, session: dict[str, Any]) -> datetime | None:
    [(at,)] = world.sql(
        "SELECT age_confirmed_at FROM platform.users WHERE id = %s",
        UUID(session["user"]["id"]),
    )
    assert at is None or isinstance(at, datetime)
    return at


def test_sign_up_records_the_18_plus_box_with_its_date(
    api: ContractClient, world: World
) -> None:
    body: dict[str, Any] = {**signup_body(), "age_confirmed": True}
    session = api.post("/auth/signup", json=body, status=201)
    at = confirmed_at(world, session)
    assert at is not None and datetime.now(UTC) - at < timedelta(minutes=1)
    assert "age_confirmed" not in str(api.get("/me", access(session)))


def test_an_older_app_signs_up_and_nothing_is_recorded(
    api: ContractClient, world: World
) -> None:
    session = api.post("/auth/signup", json=signup_body(), status=201)
    assert confirmed_at(world, session) is None


@pytest.mark.parametrize("value", [False, "true", 1, None])
def test_an_unticked_or_odd_box_creates_no_account(
    api: ContractClient, world: World, value: object
) -> None:
    body: dict[str, Any] = {**signup_body(), "age_confirmed": value}
    api.post("/auth/signup", json=body, status=422)
    assert world.count("users") == 0
