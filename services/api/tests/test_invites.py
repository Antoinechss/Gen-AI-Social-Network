"""Invite codes: while sign-up asks for one, a code makes exactly one account."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from platform_api.app import create_app
from platform_api.moderation.fake import FakeClassifier
from platform_api.queries.invites import code_hash
from platform_api.security import AccessTokens
from platform_api.settings import Settings
from tests.conftest import TEST_SECRET
from tests.contract import ContractClient
from tests.world import World, ago

pytestmark = pytest.mark.integration

CODE = "7KQ2M-X9D4R"


@dataclass
class Closed:
    api: ContractClient
    world: World
    classifier: FakeClassifier


@pytest.fixture
def closed(settings: Settings) -> Iterator[Closed]:
    fake = FakeClassifier()
    invited = settings.model_copy(update={"signup_mode": "invite"})
    with TestClient(create_app(invited, classifier=fake)) as http:
        world = World(settings.database_url, AccessTokens(TEST_SECRET))
        yield Closed(ContractClient(http), world, fake)


def invite(
    world: World, code: str = CODE, days: float = -30, revoked: bool = False
) -> None:
    world.sql(
        "INSERT INTO platform.invite_codes (id, code_hash, last4, label, expires_at, "
        "revoked_at, revoked_by, created_by) VALUES (%s, %s, %s, 'a tester', %s, %s, "
        "%s, 'admin') RETURNING 1",
        uuid4(),
        code_hash(code),
        code[-4:],
        ago(days=days),
        ago(hours=1) if revoked else None,
        "admin" if revoked else None,
    )


def sign_up(c: Closed, name: str, status: int = 201, **extra: Any) -> dict[str, Any]:
    body = {
        "method": "email",
        "email": f"{name}@private-mail.test",
        "password": "correct-horse-battery",
        "username": name,
    }
    answer: dict[str, Any] = c.api.post(
        "/auth/signup", json=body | extra, status=status
    )
    return answer


def used(world: World) -> int:
    return world.count("invite_codes", "used_at IS NOT NULL")


def test_the_options_say_whether_a_code_is_needed(
    closed: Closed, api: ContractClient
) -> None:
    assert closed.api.get("/auth/signup-options") == {"invite_required": True}
    assert api.get("/auth/signup-options") == {"invite_required": False}


def test_a_code_makes_one_account_however_it_is_typed(closed: Closed) -> None:
    invite(closed.world)

    sign_up(closed, "sam", invite_code=" 7kq2m x9d4r ")

    assert used(closed.world) == 1
    again = sign_up(closed, "ana", 422, invite_code=CODE)
    assert again["code"] == "invite_invalid"
    assert closed.world.count("users") == 1


@pytest.mark.parametrize("how", ["missing", "unknown", "expired", "revoked"])
def test_every_bad_code_gets_the_same_answer_and_costs_nothing(
    closed: Closed, how: str
) -> None:
    if how == "expired":
        invite(closed.world, days=1)
    if how == "revoked":
        invite(closed.world, revoked=True)
    extra = {} if how == "missing" else {"invite_code": CODE}

    problem = sign_up(closed, "sam", 422, **extra)

    assert problem["code"] == "invite_invalid"
    assert problem["errors"][0]["pointer"] == "/invite_code"
    assert closed.classifier.calls == []  # the username was never sent to be judged
    assert closed.world.count("users") == 0


def test_a_failed_sign_up_leaves_the_code_unused(closed: Closed) -> None:
    invite(closed.world)
    closed.world.user("sam")

    assert sign_up(closed, "sam", 409, invite_code=CODE)["code"] == "username_taken"

    assert used(closed.world) == 0
    sign_up(closed, "sam_two", invite_code=CODE)


def test_erasing_the_account_keeps_the_code_used(closed: Closed) -> None:
    invite(closed.world)
    session = sign_up(closed, "sam", invite_code=CODE)

    closed.api.delete("/me", session["tokens"]["access_token"], status=202)

    assert closed.world.sql(
        "SELECT used_at IS NOT NULL, used_by FROM platform.invite_codes"
    ) == [(True, None)]


def test_an_open_server_ignores_a_code(api: ContractClient, world: World) -> None:
    api.post(
        "/auth/signup",
        json={
            "method": "email",
            "email": "sam@private-mail.test",
            "password": "correct-horse-battery",
            "username": "sam",
            "invite_code": "NOPE",
        },
        status=201,
    )
    assert world.count("invite_codes") == 0


def test_the_admin_tool_hashes_codes_the_same_way() -> None:
    # The same vector as services/agents' tests/test_admin_invites.py.
    assert code_hash("7kq2m-x9d4r").hex() == (
        "0a2009d2bc75ef2638b0f69afa46cb6d69fa98a109f5c481af79deda367e1344"
    )
