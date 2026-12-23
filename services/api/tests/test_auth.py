"""Anonymous devices, sign-up, login, refresh and logout."""

from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from platform_api.app import create_app
from platform_api.rate_limit import LIMITS
from platform_api.security import AccessTokens, Identity
from platform_api.settings import Settings
from tests.contract import EMAIL_DOMAIN, ContractClient, check_response
from tests.world import World

pytestmark = pytest.mark.integration

EMAIL = f"sam@{EMAIL_DOMAIN}"
PASSWORD = "a long test password"


def signup_body(**overrides: str) -> dict[str, str]:
    body = {
        "method": "email",
        "email": EMAIL,
        "password": PASSWORD,
        "username": "sam_eats",
    }
    return body | overrides


def login_body(**overrides: str) -> dict[str, str]:
    return {"method": "email", "email": EMAIL, "password": PASSWORD} | overrides


def access(session: dict[str, Any]) -> str:
    return str(session["tokens"]["access_token"])


def refresh_body(session: dict[str, Any]) -> dict[str, str]:
    return {"refresh_token": session["tokens"]["refresh_token"]}


# --- Anonymous devices ---


def test_anonymous_sessions_can_read_and_refresh(
    api: ContractClient, world: World
) -> None:
    api.post("/auth/anonymous", status=201)  # the body is optional
    body = {"platform": "ios", "app_version": "1.0.0"}
    session = api.post("/auth/anonymous", json=body, status=201)
    assert world.count("devices", "platform = 'ios' AND app_version = '1.0.0'") == 1
    api.get("/feed/for-you", access(session))

    refreshed = api.post("/auth/refresh", json=refresh_body(session))
    assert refreshed["kind"] == "anonymous"
    api.get("/feed/for-you", access(refreshed))


@pytest.mark.parametrize(
    ("body", "pointer"),
    [
        ({"platform": "windows"}, "/platform"),
        ({"platform": None}, "/platform"),
        ({"app_version": "1" * 33}, "/app_version"),
        ({"app_version": "1\x000"}, "/app_version"),
        ({"a/b~c": 1}, "/a~1b~0c"),
    ],
)
def test_anonymous_session_validation(
    api: ContractClient, body: dict[str, Any], pointer: str
) -> None:
    problem = api.post("/auth/anonymous", json=body, status=422)
    assert [error["pointer"] for error in problem["errors"]] == [pointer]


# --- Sign-up ---


def test_signing_up_hashes_the_password_and_hides_the_email(
    api: ContractClient, world: World
) -> None:
    session = api.post("/auth/signup", json=signup_body(), status=201)
    assert session["kind"] == "user"
    assert set(session["user"]) == {"id", "username", "created_at"}
    assert api.get("/me", access(session)) == {
        **session["user"],
        "email": EMAIL,  # theirs, on /me only
        "is_spawner": False,
        "spawns_left": 0,
        "email_confirmed": False,
        "confirmation_prompt": False,
        "has_password": True,
        "ai_consent": None,
    }

    ((email, password_hash),) = world.sql(
        "SELECT email, password_hash FROM platform.user_credentials"
    )
    assert email == EMAIL
    assert str(password_hash).startswith("$argon2id$")
    assert PASSWORD not in str(password_hash)


def test_refresh_tokens_are_only_stored_hashed(
    api: ContractClient, world: World
) -> None:
    session = api.post("/auth/anonymous", status=201)
    ((stored,),) = world.sql("SELECT token_hash FROM platform.refresh_tokens")
    assert isinstance(stored, bytes) and len(stored) == 32
    assert session["tokens"]["refresh_token"].encode() not in stored


def test_usernames_are_unique_and_an_address_never_says_it_is_used(
    api: ContractClient, world: World
) -> None:
    api.post("/auth/signup", json=signup_body(), status=201)
    other = f"other@{EMAIL_DOMAIN}"

    problem = api.post("/auth/signup", json=signup_body(email=other), status=409)
    assert problem["code"] == "username_taken"
    assert world.count("users") == 1  # the failed sign-up left nothing behind
    # The same address is not refused (ADR 0060): it is only reserved once confirmed.
    for i, email in enumerate((EMAIL, EMAIL.upper())):
        body = signup_body(email=email, username=f"another{i}")
        api.post("/auth/signup", json=body, status=201)
    assert world.count("users") == 3


def test_agent_handles_cannot_be_used_as_usernames(
    api: ContractClient, world: World
) -> None:
    world.agent("nova_chef")
    body = signup_body(username="nova_chef")
    problem = api.post("/auth/signup", json=body, status=409)
    assert problem["code"] == "username_taken"


@pytest.mark.parametrize(
    ("body", "pointer"),
    [
        (signup_body(username="No Spaces"), "/username"),
        (signup_body(username="ab"), "/username"),
        (signup_body(username="sam\n"), "/username"),
        (signup_body(email="not-an-email"), "/email"),
        (signup_body(email="sam\x00@example.com"), "/email"),
        (signup_body(password="short"), "/password"),
        (signup_body(password="x" * 257), "/password"),
        (signup_body(extra="field"), "/extra"),
        (signup_body(method="carrier-pigeon"), "/method"),
        ({"method": "email", "email": EMAIL, "password": PASSWORD}, "/username"),
        ({"method": ["email"]}, "/method"),
        ({}, "/method"),
        ([], "/method"),
    ],
)
def test_signup_validation_points_at_the_field(
    api: ContractClient, body: Any, pointer: str
) -> None:
    problem = api.post("/auth/signup", json=body, status=422)
    assert problem["code"] == "validation_failed"
    assert [error["pointer"] for error in problem["errors"]] == [pointer]
    assert PASSWORD not in str(problem)


def test_invalid_json_is_a_422(api: ContractClient) -> None:
    response = api.http.post(
        "/v0/auth/login", content=b"{", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422
    assert response.json()["errors"] == [
        {"pointer": "", "message": "The body must be valid JSON."}
    ]


@pytest.mark.parametrize(
    ("path", "body", "status"),
    [
        ("/auth/refresh", rb'{"refresh_token": "\ud83d"}', 401),
        ("/auth/anonymous", rb'{"app_version": "\ud83d"}', 422),
        ("/auth/anonymous", rb'{"\ud83d": 1}', 422),
        ("/auth/login", rb'{"method": "\ud83d"}', 422),
        (
            "/auth/login",
            rb'{"method": "email", "email": "a@b.co", "password": "0123456789\ud83d"}',
            422,
        ),
        ("/auth/anonymous", b'{"app_version": "\xff"}', 422),
        ("/auth/anonymous", b'{"app_version": NaN}', 422),
    ],
)
def test_invalid_unicode_and_json_never_crash(
    api: ContractClient, path: str, body: bytes, status: int
) -> None:
    headers = {"Content-Type": "application/json"}
    response = api.http.post(f"/v0{path}", content=body, headers=headers)
    check_response("POST", path, response)
    assert response.status_code == status


@pytest.mark.parametrize("operation", ["signup", "login"])
def test_oauth_is_not_available_yet(api: ContractClient, operation: str) -> None:
    body = {"method": "oauth", "provider": "apple", "id_token": "token"}
    if operation == "signup":
        body["username"] = "sam_eats"
    problem = api.post(f"/auth/{operation}", json=body, status=422)
    assert problem["errors"][0]["pointer"] == "/method"


# --- Login ---


def test_logging_in(api: ContractClient) -> None:
    created = api.post("/auth/signup", json=signup_body(), status=201)
    for email in (EMAIL, EMAIL.upper()):
        session = api.post("/auth/login", json=login_body(email=email))
        assert session["user"] == created["user"]
        api.get("/me", access(session))


def test_wrong_passwords_and_unknown_accounts_look_the_same(
    api: ContractClient, world: World
) -> None:
    api.post("/auth/signup", json=signup_body(), status=201)
    world.user("seeded")  # has no credentials
    wrong = api.post(
        "/auth/login", json=login_body(password="not the password"), status=401
    )
    unknown = api.post(
        "/auth/login", json=login_body(email=f"nobody@{EMAIL_DOMAIN}"), status=401
    )
    assert wrong == unknown
    assert wrong["code"] == "invalid_credentials"


@pytest.mark.parametrize("operation", ["signup", "login"])
def test_signing_in_attaches_the_devices_history(
    api: ContractClient, world: World, operation: str
) -> None:
    post = world.post(world.agent("nova_chef"))
    device = world.device()
    event = {
        "post_id": str(post),
        "view_id": str(uuid4()),
        "watch_time_ms": 1000,
        "completion": 0.5,
    }
    api.post("/views", device, json={"events": [event]}, status=202)
    api.post(f"/posts/{post}/share", device, status=201)

    if operation == "signup":
        session = api.post("/auth/signup", device, json=signup_body(), status=201)
    else:
        api.post("/auth/signup", json=signup_body(), status=201)
        session = api.post("/auth/login", device, json=login_body())
    first = UUID(session["user"]["id"])
    assert world.count("views", "user_id = %s", first) == 1
    assert world.count("share_links", "user_id = %s", first) == 1

    # A second account on the same device doesn't take the first one's history.
    body = signup_body(email=f"second@{EMAIL_DOMAIN}", username="second")
    api.post("/auth/signup", device, json=body, status=201)
    assert world.count("views", "user_id = %s", first) == 1
    # Both accounts are remembered on the device, for the popularity score (ADR 0073).
    (device_id,) = world.sql(
        "SELECT device_id FROM platform.account_devices WHERE user_id = %s", first
    )[0]
    assert world.count("account_devices", "device_id = %s", device_id) == 2


@pytest.mark.parametrize("path", ["/auth/signup", "/auth/login"])
def test_signing_in_rejects_tokens_that_are_not_a_devices(
    api: ContractClient, world: World, path: str
) -> None:
    user = world.user("already_in")
    body = signup_body() if path == "/auth/signup" else login_body()
    assert api.post(path, user.token, json=body, status=401)["code"] == "invalid_token"
    assert api.post(path, "junk", json=body, status=401)["code"] == "invalid_token"


# --- Tokens ---


def test_bad_tokens_are_rejected(api: ContractClient, world: World) -> None:
    user = world.user("sam_eats")
    identity = Identity("user", user.id)
    expired = world.tokens.issue(identity, -1)
    forged = AccessTokens(SecretStr("y" * 40)).issue(identity, 600)
    erased = world.tokens.issue(Identity("user", uuid4()), 600)
    # A user's id in a device's token doesn't identify a device.
    confused = world.tokens.issue(Identity("anonymous", user.id), 600)
    for token, code in (
        (None, "missing_token"),
        ("junk", "invalid_token"),
        (expired, "token_expired"),
        (forged, "invalid_token"),
        (erased, "invalid_token"),
        (confused, "invalid_token"),
    ):
        assert api.get("/me", token, status=401)["code"] == code


def test_refresh_tokens_are_single_use(api: ContractClient) -> None:
    first = api.post("/auth/signup", json=signup_body(), status=201)
    second = api.post("/auth/refresh", json=refresh_body(first))
    assert second["kind"] == "user" and second["user"] == first["user"]
    api.get("/me", access(second))
    third = api.post("/auth/refresh", json=refresh_body(second))

    # Using an old token again revokes the whole session: one of the two copies in
    # use was stolen, and there is no telling which.
    api.post("/auth/refresh", json=refresh_body(first), status=401)
    api.post("/auth/refresh", json=refresh_body(third), status=401)
    # Other sessions aren't affected.
    other = api.post("/auth/login", json=login_body())
    api.post("/auth/refresh", json=refresh_body(other))


def test_expired_and_unknown_refresh_tokens_are_rejected(
    api: ContractClient, world: World
) -> None:
    session = api.post("/auth/anonymous", status=201)
    world.sql("UPDATE platform.refresh_tokens SET expires_at = now()")
    api.post("/auth/refresh", json=refresh_body(session), status=401)
    for token in ("", "unknown", "\x00"):
        api.post("/auth/refresh", json={"refresh_token": token}, status=401)
    api.post("/auth/refresh", json={}, status=422)


def test_logout_revokes_only_the_callers_own_session(
    api: ContractClient, world: World
) -> None:
    session = api.post("/auth/signup", json=signup_body(), status=201)
    other = api.post("/auth/anonymous", status=201)

    path = "/auth/logout"
    api.post(path, access(session), json=refresh_body(other), status=204)
    other = api.post("/auth/refresh", json=refresh_body(other))  # still works

    api.post(path, access(session), json=refresh_body(session), status=204)
    api.post(path, access(session), json=refresh_body(session), status=204)
    api.post("/auth/refresh", json=refresh_body(session), status=401)
    api.get("/me", access(session))  # the access token expires on its own

    api.post(path, access(other), json=refresh_body(other), status=204)
    api.post("/auth/refresh", json=refresh_body(other), status=401)
    api.post(path, json=refresh_body(other), status=401)
    api.post(path, access(other), json={}, status=422)


# --- Rate limits ---


@pytest.fixture
def limited(settings: Settings) -> Iterator[ContractClient]:
    app = create_app(settings.model_copy(update={"rate_limits": True}))
    with TestClient(app) as http:
        yield ContractClient(http)


def test_every_limited_operation_answers_429(
    limited: ContractClient, world: World
) -> None:
    """The contract client also checks the body and the Retry-After header."""
    api = limited
    post = world.post(world.agent("nova_chef"))
    user, other = world.user("sam_eats"), world.user("other")
    event = {
        "post_id": str(post),
        "view_id": str(uuid4()),
        "watch_time_ms": 1,
        "completion": 1,
    }
    report = {"target_type": "post", "target_id": str(post), "reason": "spam"}
    share = f"/posts/{post}/share"

    for _ in range(LIMITS["anonymous"]):
        api.post("/auth/anonymous", status=201)
    api.post("/auth/anonymous", status=429)

    # These count even when the request then fails, so guesses are limited.
    for operation, body, status in (
        ("login", login_body(), 401),
        ("signup", {"method": "oauth", "provider": "apple", "id_token": "x"}, 422),
    ):
        for _ in range(LIMITS[operation]):
            api.post(f"/auth/{operation}", json=body, status=status)
        api.post(f"/auth/{operation}", json=body, status=429)

    requests: list[tuple[str, str, Any, int]] = [
        ("comment", f"/posts/{post}/comments", {"text": "hi"}, 201),
        ("share", share, None, 201),
        ("views", "/views", {"events": [event]}, 202),
        ("report", "/reports", report, 202),
    ]
    for operation, path, json, status in requests:
        for _ in range(LIMITS[operation]):
            api.post(path, user.token, json=json, status=status)
        api.post(path, user.token, json=json, status=429)
    api.post("/agents/nova_chef/share", user.token, status=429)  # same limit
    api.post(share, other.token, status=201)  # but each caller has their own

    for _ in range(LIMITS["search"]):
        api.get("/search/agents", user.token, params={"q": "nova"})
    api.get("/search/agents", user.token, params={"q": "nova"}, status=429)
