"""Usernames with dots and underscores (ADR 0062): the rule, and uniqueness by key."""

from typing import Any

import pytest

from tests.contract import EMAIL_DOMAIN, ContractClient
from tests.test_auth import signup_body
from tests.world import World

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "username", ["jade.vnc", "jade_vnc", "a.b.c", "x1.y2_z3", "abc", "a" * 30, "9.9"]
)
def test_a_name_that_follows_the_rule_can_sign_up(
    api: ContractClient, username: str
) -> None:
    session = api.post("/auth/signup", json=signup_body(username=username), status=201)
    assert session["user"]["username"] == username


@pytest.mark.parametrize(
    "username",
    [
        ".jade",
        "jade.",
        "_jade",
        "jade_",
        "ja..de",
        "ja__de",
        "ja._de",
        "ja_.de",
        "ab",
        "a" * 31,
        "Jade.vnc",
        "jade vnc",
        "jade-vnc",
        "jadé.vnc",
        "jade\n",
    ],
)
def test_a_name_that_breaks_the_rule_is_refused_at_the_username(
    api: ContractClient, username: str
) -> None:
    problem = api.post("/auth/signup", json=signup_body(username=username), status=422)
    assert [e["pointer"] for e in problem["errors"]] == ["/username"]


def test_dots_and_underscores_do_not_make_a_name_different(
    api: ContractClient, world: World
) -> None:
    api.post("/auth/signup", json=signup_body(username="jade.vnc"), status=201)
    for i, clash in enumerate(("jadevnc", "jade_vnc", "j.a.d.e.v.n.c", "jade.v_nc")):
        body = signup_body(email=f"other{i}@{EMAIL_DOMAIN}", username=clash)
        assert (
            api.post("/auth/signup", json=body, status=409)["code"] == "username_taken"
        )
    assert world.count("users") == 1
    body = signup_body(email=f"fine@{EMAIL_DOMAIN}", username="jade.vncx")
    api.post("/auth/signup", json=body, status=201)


def test_a_genials_handle_takes_its_dotted_look_alikes_too(
    api: ContractClient, world: World
) -> None:
    world.agent("nova_chef")
    world.sql(
        "INSERT INTO platform.reserved_handles (handle, reason) VALUES ('long_gone', 'purged')"
    )
    for username in ("nova.chef", "novachef", "nova_chef", "long.gone", "longgone"):
        body = signup_body(username=username)
        assert (
            api.post("/auth/signup", json=body, status=409)["code"] == "username_taken"
        )


def test_a_rename_follows_the_same_rule_and_frees_its_own_key(
    api: ContractClient, world: World
) -> None:
    user = world.user("jadevnc")
    world.user("sam_eats")
    # Its own key is free to it: adding a dot to one's own name.
    assert (
        api.patch("/me", user.token, json={"username": "jade.vnc"})["username"]
        == "jade.vnc"
    )
    # Another's key is not.
    problem = api.patch("/me", user.token, json={"username": "sam.eats"}, status=409)
    assert problem["code"] == "username_taken"
    for bad in ("jade..vnc", ".jade", "jade_"):
        problem = api.patch("/me", user.token, json={"username": bad}, status=422)
        assert [e["pointer"] for e in problem["errors"]] == ["/username"]


def test_a_name_from_before_the_rule_stays_valid_and_keeps_its_key(
    api: ContractClient, world: World
) -> None:
    older = world.user(
        "_odd__name_"
    )  # allowed before: leading, trailing and doubled `_`
    me: Any = api.get("/me", older.token)
    assert me["username"] == "_odd__name_"
    # Its key is taken: oddname.
    body = signup_body(username="odd.name")
    assert api.post("/auth/signup", json=body, status=409)["code"] == "username_taken"
    # It can leave for a name that follows the rule.
    assert (
        api.patch("/me", older.token, json={"username": "odd.name"})["username"]
        == "odd.name"
    )
