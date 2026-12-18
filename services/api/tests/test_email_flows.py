"""Confirming an email, recovering a password, changing the address (ADR 0060)."""

import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from platform_api.app import create_app
from platform_api.email.fake import FakeSender
from platform_api.email.sender import Email
from platform_api.queries.expiry import sweep
from platform_api.settings import Settings
from tests.contract import EMAIL_DOMAIN, ContractClient
from tests.test_auth import (
    EMAIL,
    PASSWORD,
    access,
    login_body,
    refresh_body,
    signup_body,
)
from tests.test_spawn import FORM
from tests.world import World

pytestmark = pytest.mark.integration

NEW_PASSWORD = "another long password"
NEW_EMAIL = f"sam.new@{EMAIL_DOMAIN}"


def code_in(email: Email) -> str:
    match = re.search(r"\n(\d{6})\n", email.text)
    assert match, email.kind
    return match[1]


def sent(mailer: FakeSender, kind: str) -> list[Email]:
    return [email for email in mailer.outbox if email.kind == kind]


_world: list[World] = []


@pytest.fixture(autouse=True)
def _arrange(world: World) -> Iterator[None]:
    _world[:] = [world]
    yield
    _world.clear()


def a_minute_later() -> None:
    """The limits count a minute, an hour and a day: this is the minute passing, so a test
    can ask for a second code. The tests of the limits don't call it."""
    _world[0].sql(
        "UPDATE platform.email_events SET created_at = created_at - interval '2 minutes'"
    )


def sign_up(api: ContractClient, **overrides: str) -> dict[str, Any]:
    session: dict[str, Any] = api.post(
        "/auth/signup", json=signup_body(**overrides), status=201
    )
    a_minute_later()
    return session


def confirm(api: ContractClient, session: dict[str, Any], code: str) -> Any:
    return api.post("/me/email/confirm", access(session), json={"code": code})


def confirmed_account(api: ContractClient, mailer: FakeSender) -> dict[str, Any]:
    session = sign_up(api)
    confirm(api, session, code_in(sent(mailer, "confirm_code")[-1]))
    return session


# --- Confirming ---


def test_sign_up_sends_a_code_and_an_unconfirmed_account_cannot_comment(
    api: ContractClient, world: World, mailer: FakeSender
) -> None:
    post = world.post(world.agent("nova_chef"))
    session = sign_up(api)
    (email,) = sent(mailer, "confirm_code")
    assert email.to == EMAIL

    me = api.get("/me", access(session))
    assert (me["email_confirmed"], me["confirmation_prompt"], me["has_password"]) == (
        False,
        False,
        True,
    )
    for path, body in (
        (f"/posts/{post}/comments", {"text": "hi"}),
        ("/spawn/genials", FORM),
        ("/me/genials/nova_chef/nudges", {"text": "x"}),
    ):
        problem = api.post(path, access(session), json=body, status=403)
        assert problem["code"] == "email_not_confirmed", path
    api.put(f"/posts/{post}/reaction", access(session), json={"type": "like"})

    me = confirm(api, session, code_in(email))
    assert me["email_confirmed"] is True
    api.post(
        f"/posts/{post}/comments", access(session), json={"text": "hi"}, status=201
    )
    problem = api.post("/me/email/code", access(session), status=409)
    assert problem["code"] == "email_already_confirmed"


def test_five_wrong_codes_burn_the_code(
    api: ContractClient, mailer: FakeSender
) -> None:
    session = sign_up(api)
    right = code_in(sent(mailer, "confirm_code")[0])
    wrong = "000000" if right != "000000" else "111111"
    for _ in range(5):
        problem = api.post(
            "/me/email/confirm", access(session), json={"code": wrong}, status=422
        )
        assert problem["code"] == "invalid_code"
    problem = api.post(
        "/me/email/confirm", access(session), json={"code": right}, status=429
    )
    assert problem["code"] == "too_many_attempts"
    # A new code works, and replaces the burned one.
    api.post("/me/email/code", access(session), status=204)
    assert confirm(api, session, code_in(sent(mailer, "confirm_code")[-1]))[
        "email_confirmed"
    ]


def test_an_expired_or_used_code_is_the_same_invalid_code(
    api: ContractClient, world: World, mailer: FakeSender
) -> None:
    session = sign_up(api)
    code = code_in(sent(mailer, "confirm_code")[0])
    world.sql(
        "UPDATE platform.email_codes SET expires_at = %s",
        datetime.now(UTC) - timedelta(minutes=1),
    )
    problem = api.post(
        "/me/email/confirm", access(session), json={"code": code}, status=422
    )
    assert problem["code"] == "invalid_code"
    assert world.sql("SELECT attempts FROM platform.email_codes") == [(0,)]


def test_a_code_is_stored_only_as_a_keyed_hash(
    api: ContractClient, world: World, mailer: FakeSender
) -> None:
    sign_up(api)
    code = code_in(sent(mailer, "confirm_code")[0])
    ((stored,),) = world.sql("SELECT code_hash FROM platform.email_codes")
    assert code.encode() not in bytes(stored)  # type: ignore[call-overload]
    assert len(bytes(stored)) == 32  # type: ignore[call-overload]
    assert world.count("email_events") >= 1
    assert EMAIL not in str(world.sql("SELECT * FROM platform.email_events"))


# --- An address is reserved by confirmation ---


def test_signing_up_with_a_confirmed_address_looks_the_same_and_warns_its_owner(
    api: ContractClient, world: World, mailer: FakeSender
) -> None:
    owner = confirmed_account(api, mailer)
    mailer.outbox.clear()
    squatter = sign_up(api, username="squatter", password="squatter long password")
    assert set(squatter) == set(owner)  # the same answer
    assert sent(mailer, "confirm_code") == []
    (notice,) = sent(mailer, "address_used")
    assert notice.to == EMAIL
    # It can never be confirmed, and the owner is untouched.
    problem = api.post(
        "/me/email/confirm", access(squatter), json={"code": "123456"}, status=422
    )
    assert problem["code"] == "invalid_code"
    api.post("/auth/login", json=login_body(), status=200)
    api.post("/me/email/code", access(squatter), status=204)  # nothing to confirm with
    assert api.get("/me", access(owner))["email_confirmed"] is True


# --- The accounts that existed before ---


def test_an_older_account_is_reminded_at_sign_in_and_never_refused(
    api: ContractClient, world: World, mailer: FakeSender
) -> None:
    post = world.post(world.agent("nova_chef"))
    session = sign_up(api)
    world.sql("UPDATE platform.user_credentials SET confirmation_required = false")
    world.sql("DELETE FROM platform.email_codes")  # as for an account from before
    mailer.outbox.clear()

    api.post(
        f"/posts/{post}/comments", access(session), json={"text": "hi"}, status=201
    )
    login = api.post("/auth/login", json=login_body())
    (reminder,) = sent(mailer, "confirm_code")
    me = api.get("/me", access(login))
    assert (me["email_confirmed"], me["confirmation_prompt"]) == (False, True)
    api.post("/auth/login", json=login_body())  # once a day
    assert len(sent(mailer, "confirm_code")) == 1

    assert confirm(api, login, code_in(reminder))["confirmation_prompt"] is False
    # Their address stays theirs, though they hadn't confirmed when it was claimed.


def test_an_older_accounts_address_stays_reserved(
    api: ContractClient, world: World, mailer: FakeSender
) -> None:
    sign_up(api)
    world.sql("UPDATE platform.user_credentials SET confirmation_required = false")
    mailer.outbox.clear()
    sign_up(api, username="squatter", password="squatter long password")
    assert sent(mailer, "confirm_code") == []
    assert len(sent(mailer, "address_used")) == 1
    api.post("/auth/login", json=login_body(), status=200)


# --- Forgotten passwords ---


def test_forgot_password_answers_the_same_for_every_address(
    api: ContractClient, mailer: FakeSender
) -> None:
    confirmed_account(api, mailer)
    mailer.outbox.clear()
    body = {"email": f"nobody@{EMAIL_DOMAIN}"}
    assert api.post("/auth/password/forgot", json=body, status=204) is None
    assert mailer.outbox == []
    assert api.post("/auth/password/forgot", json={"email": EMAIL}, status=204) is None
    (email,) = sent(mailer, "reset_code")
    assert email.to == EMAIL
    # A second request in the same minute is answered the same, and sends nothing.
    api.post("/auth/password/forgot", json={"email": EMAIL}, status=204)
    assert len(sent(mailer, "reset_code")) == 1


def test_resetting_a_password_signs_out_every_device(
    api: ContractClient, mailer: FakeSender
) -> None:
    first = confirmed_account(api, mailer)
    second = api.post("/auth/login", json=login_body())
    api.post("/auth/password/forgot", json={"email": EMAIL}, status=204)
    code = code_in(sent(mailer, "reset_code")[0])
    reset = {"email": EMAIL, "code": code, "new_password": NEW_PASSWORD}

    wrong = reset | {"code": "000000" if code != "000000" else "111111"}
    problem = api.post("/auth/password/reset", json=wrong, status=422)
    assert problem["code"] == "invalid_code"
    nobody = reset | {"email": f"nobody@{EMAIL_DOMAIN}"}
    assert api.post("/auth/password/reset", json=nobody, status=422)["code"] == (
        "invalid_code"
    )
    assert api.post("/auth/password/reset", json=reset, status=204) is None

    for session in (first, second):
        api.get("/me", access(session), status=401)
        api.post("/auth/refresh", json=refresh_body(session), status=401)
    api.post("/auth/login", json=login_body(), status=401)
    api.post("/auth/login", json=login_body(password=NEW_PASSWORD), status=200)
    assert len(sent(mailer, "password_changed")) == 1
    api.post("/auth/password/reset", json=reset, status=422)  # used once


def test_a_reset_confirms_the_address(api: ContractClient, mailer: FakeSender) -> None:
    sign_up(api)
    api.post("/auth/password/forgot", json={"email": EMAIL}, status=204)
    code = code_in(sent(mailer, "reset_code")[0])
    body = {"email": EMAIL, "code": code, "new_password": NEW_PASSWORD}
    api.post("/auth/password/reset", json=body, status=204)
    session = api.post("/auth/login", json=login_body(password=NEW_PASSWORD))
    assert api.get("/me", access(session))["email_confirmed"] is True


# --- Changing the password ---


def test_changing_the_password_needs_the_current_one_and_signs_out_the_others(
    api: ContractClient, mailer: FakeSender
) -> None:
    here = confirmed_account(api, mailer)
    elsewhere = api.post("/auth/login", json=login_body())
    body = {"current_password": "not the password", "new_password": NEW_PASSWORD}
    problem = api.post("/me/password", access(here), json=body, status=403)
    assert problem["code"] == "wrong_password"

    body = {"current_password": PASSWORD, "new_password": NEW_PASSWORD}
    fresh = api.post("/me/password", access(here), json=body)
    assert fresh["kind"] == "user"
    api.get("/me", access(fresh))  # this device carries on
    for old in (here, elsewhere):
        api.get("/me", access(old), status=401)
        api.post("/auth/refresh", json=refresh_body(old), status=401)
    api.post("/auth/refresh", json=refresh_body(fresh), status=200)
    api.post("/auth/login", json=login_body(), status=401)
    api.post("/auth/login", json=login_body(password=NEW_PASSWORD), status=200)
    assert len(sent(mailer, "password_changed")) == 1


def test_wrong_current_passwords_are_limited(
    api: ContractClient, mailer: FakeSender
) -> None:
    session = confirmed_account(api, mailer)
    body = {"current_password": "not the password", "new_password": NEW_PASSWORD}
    for _ in range(5):
        api.post("/me/password", access(session), json=body, status=403)
    api.post("/me/password", access(session), json=body, status=429)
    right = {"current_password": PASSWORD, "new_password": NEW_PASSWORD}
    api.post("/me/password", access(session), json=right, status=429)


# --- Changing the address ---


def test_changing_the_address_is_confirmed_on_the_new_one(
    api: ContractClient, mailer: FakeSender
) -> None:
    session = confirmed_account(api, mailer)
    mailer.outbox.clear()
    wrong = {"new_email": NEW_EMAIL, "password": "not the password"}
    api.post("/me/email", access(session), json=wrong, status=403)
    body = {"new_email": NEW_EMAIL, "password": PASSWORD}
    assert api.post("/me/email", access(session), json=body, status=204) is None

    (code_email,) = sent(mailer, "change_code")
    (warning,) = sent(mailer, "change_warning")
    assert (code_email.to, warning.to) == (NEW_EMAIL, EMAIL)
    api.post("/auth/login", json=login_body(), status=200)  # the old one still works
    api.post("/auth/login", json=login_body(email=NEW_EMAIL), status=401)

    # Asked again later, the code is sent again (to the new address).
    a_minute_later()
    api.post("/me/email/code", access(session), status=204)
    again = sent(mailer, "change_code")[-1]
    assert again.to == NEW_EMAIL
    assert confirm(api, session, code_in(again))["email_confirmed"] is True
    (notice,) = sent(mailer, "email_changed")
    assert notice.to == EMAIL
    api.post("/auth/login", json=login_body(), status=401)
    api.post("/auth/login", json=login_body(email=NEW_EMAIL), status=200)


def test_changing_to_someone_elses_address_answers_the_same(
    api: ContractClient, world: World, mailer: FakeSender
) -> None:
    owner = confirmed_account(api, mailer)
    other = sign_up(
        api,
        email=NEW_EMAIL,
        username="other_one",
    )
    api.post(
        "/me/email/confirm",
        access(other),
        json={"code": code_in(sent(mailer, "confirm_code")[-1])},
    )
    mailer.outbox.clear()
    body = {"new_email": NEW_EMAIL, "password": PASSWORD}
    api.post("/me/email", access(owner), json=body, status=204)
    assert sent(mailer, "change_code") == []
    assert [e.to for e in sent(mailer, "address_used")] == [NEW_EMAIL]
    assert [e.to for e in sent(mailer, "change_warning")] == [EMAIL]
    problem = api.post(
        "/me/email/confirm", access(owner), json={"code": "123456"}, status=422
    )
    assert problem["code"] == "invalid_code"
    same = {"new_email": EMAIL, "password": PASSWORD}
    api.post("/me/email", access(owner), json=same, status=422)


# --- Limits ---


def test_the_daily_cap_stops_every_email(settings: Settings) -> None:
    capped = settings.model_copy(update={"email_daily_cap": 1})
    app = create_app(capped)
    with TestClient(app) as http:
        api = ContractClient(http)
        sender = http.app.state.services.mailer  # type: ignore[attr-defined]
        first = api.post("/auth/signup", json=signup_body(), status=201)
        api.post(
            "/auth/signup",
            json=signup_body(email=NEW_EMAIL, username="second"),
            status=201,
        )
        assert len(sender.outbox) == 1  # the second one got no code
        problem = api.post("/me/email/code", access(first), status=429)
        assert problem["code"] == "rate_limited"


def test_a_resend_is_limited_per_address(
    api: ContractClient, mailer: FakeSender
) -> None:
    session = api.post("/auth/signup", json=signup_body(), status=201)
    problem = api.post("/me/email/code", access(session), status=429)
    assert problem["code"] == "rate_limited"
    assert len(sent(mailer, "confirm_code")) == 1


# --- Expiry ---


def test_unconfirmed_accounts_expire_after_48_hours_but_not_the_older_ones(
    api: ContractClient, world: World, mailer: FakeSender, http: TestClient
) -> None:
    import asyncio

    fresh = sign_up(api, username="fresh", email=f"fresh@{EMAIL_DOMAIN}")
    stale = sign_up(api, username="stale", email=f"stale@{EMAIL_DOMAIN}")
    old_one = sign_up(api, username="old_one", email=f"old@{EMAIL_DOMAIN}")
    kept = sign_up(api, username="kept", email=f"kept@{EMAIL_DOMAIN}")
    world.sql(
        "UPDATE platform.user_credentials SET email_confirmed_at = now() "
        "WHERE user_id = %s",
        kept["user"]["id"],
    )
    world.sql(
        "UPDATE platform.user_credentials SET confirmation_required = false "
        "WHERE user_id = %s",
        old_one["user"]["id"],
    )
    world.sql(
        "UPDATE platform.users SET created_at = %s WHERE username <> 'fresh'",
        datetime.now(UTC) - timedelta(hours=49),
    )
    world.sql(
        "UPDATE platform.email_codes SET expires_at = %s",
        datetime.now(UTC) - timedelta(days=2),
    )

    erased = asyncio.run(sweep(http.app.state.services))  # type: ignore[attr-defined]
    assert erased == 1
    assert {name for (name,) in world.sql("SELECT username FROM platform.users")} == {
        "fresh",
        "old_one",
        "kept",
    }
    api.get("/me", access(stale), status=401)
    api.get("/me", access(fresh))
    assert world.count("email_codes", "expires_at < now() - interval '1 day'") == 0
    # The username is free again.
    sign_up(api, username="stale", email=f"stale@{EMAIL_DOMAIN}")


def test_the_gate_can_be_switched_off(settings: Settings, world: World) -> None:
    off = settings.model_copy(update={"require_confirmed_email": False})
    with TestClient(create_app(off)) as http:
        api = ContractClient(http)
        post = world.post(world.agent("nova_chef"))
        session = sign_up(api)
        api.post(
            f"/posts/{post}/comments", access(session), json={"text": "hi"}, status=201
        )
