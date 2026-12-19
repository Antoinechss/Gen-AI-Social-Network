"""Sign in with Apple (ADR 0060): the token check, and the sign-up and sign-in around it."""

import asyncio
import hashlib
import json
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from pydantic import SecretStr

from platform_api.app import create_app
from platform_api.apple import (
    ISSUER,
    AppleIdentity,
    AppleRejected,
    RemoteAppleVerifier,
)
from platform_api.settings import Settings
from tests.contract import ContractClient
from tests.world import World

AUDIENCE = "app.genialsocial.test"
NONCE = "a-raw-nonce-0123456789"


class Apple:
    """A stand-in for Apple: a key pair, a server for the public key, and signed tokens."""

    def __init__(self) -> None:
        self.key = rsa.generate_private_key(65537, 2048)
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key()))
        jwk |= {"kid": "k1", "alg": "RS256", "use": "sig"}
        body = json.dumps({"keys": [jwk]}).encode()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: object) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/auth/keys"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def token(self, **claims: Any) -> str:
        now = int(time.time())
        base: dict[str, Any] = {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "sub": "001234.abcdef",
            "iat": now,
            "exp": now + 600,
            "email": "sam@privaterelay.example",
            "email_verified": "true",
            "nonce": hashlib.sha256(NONCE.encode()).hexdigest(),
        }
        merged = {k: v for k, v in (base | claims).items() if v is not None}
        return jwt.encode(merged, self.key, algorithm="RS256", headers={"kid": "k1"})

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture(scope="module")
def apple() -> Iterator[Apple]:
    stand_in = Apple()
    yield stand_in
    stand_in.close()


@pytest.fixture
def verifier(apple: Apple) -> RemoteAppleVerifier:
    return RemoteAppleVerifier((AUDIENCE,), keys_url=apple.url, timeout_s=2)


def check(verifier: RemoteAppleVerifier, token: str, nonce: str | None = NONCE) -> Any:
    return asyncio.run(verifier.verify(SecretStr(token), nonce))


# --- The token check (no database) ---


def test_a_valid_token_gives_the_subject_and_the_verified_email(
    apple: Apple, verifier: RemoteAppleVerifier
) -> None:
    identity = check(verifier, apple.token())
    assert identity == AppleIdentity("001234.abcdef", "sam@privaterelay.example")
    assert check(verifier, apple.token(email_verified=True)).email is not None
    assert check(verifier, apple.token(email_verified="false")).email is None
    assert check(verifier, apple.token(email=None)).email is None


def test_the_raw_nonce_is_accepted_as_well_as_its_hash(
    apple: Apple, verifier: RemoteAppleVerifier
) -> None:
    check(verifier, apple.token(nonce=NONCE))
    check(verifier, apple.token(), nonce=None)  # none sent: nothing to compare


@pytest.mark.parametrize(
    "claims",
    [
        {"aud": "someone.elses.app"},
        {"iss": "https://evil.example"},
        {"exp": int(time.time()) - 60},
        {"nonce": "somebody-elses"},
        {"nonce": None},
        {"sub": None},
    ],
    ids=["audience", "issuer", "expired", "nonce", "no nonce", "no subject"],
)
def test_a_token_that_is_not_for_this_app_is_rejected(
    apple: Apple, verifier: RemoteAppleVerifier, claims: dict[str, Any]
) -> None:
    with pytest.raises(AppleRejected):
        check(verifier, apple.token(**claims))


def test_a_forged_or_odd_token_is_rejected(
    apple: Apple, verifier: RemoteAppleVerifier
) -> None:
    other = rsa.generate_private_key(65537, 2048)
    good = apple.token()
    forged = jwt.encode(
        jwt.decode(good, options={"verify_signature": False}),
        other,
        algorithm="RS256",
        headers={"kid": "k1"},
    )
    unsigned = jwt.encode(
        jwt.decode(good, options={"verify_signature": False}),
        None,  # type: ignore[arg-type]
        algorithm="none",
        headers={"kid": "k1"},
    )
    unknown_key = jwt.encode(
        jwt.decode(good, options={"verify_signature": False}),
        apple.key,
        algorithm="RS256",
        headers={"kid": "nope"},
    )
    for token in (forged, unsigned, unknown_key, "not.a.token", "", good[:-4] + "AAAA"):
        with pytest.raises(AppleRejected):
            check(verifier, token)


def test_nothing_of_the_token_is_in_the_error(
    apple: Apple, verifier: RemoteAppleVerifier
) -> None:
    token = apple.token(aud="other")
    with pytest.raises(AppleRejected) as rejected:
        check(verifier, token)
    assert token not in repr(rejected.value)
    assert rejected.value.__cause__ is None and rejected.value.__context__ is None


def test_keys_that_cannot_be_fetched_reject() -> None:
    down = RemoteAppleVerifier(
        (AUDIENCE,), keys_url="http://127.0.0.1:9/keys", timeout_s=1
    )
    with pytest.raises(AppleRejected):
        check(down, "a.b.c")


def test_an_empty_audience_is_refused() -> None:
    with pytest.raises(ValueError):
        RemoteAppleVerifier(())


# --- The API around it (database) ---


class FakeApple:
    """Says who the token is without checking a signature: the check is tested above."""

    def __init__(self) -> None:
        self.people: dict[str, AppleIdentity] = {
            "good": AppleIdentity("sub-1", "sam@privaterelay.example"),
            "no-email": AppleIdentity("sub-2", None),
        }
        self.nonces: list[str | None] = []

    async def verify(self, id_token: SecretStr, nonce: str | None) -> AppleIdentity:
        self.nonces.append(nonce)
        try:
            return self.people[id_token.get_secret_value()]
        except KeyError:
            raise AppleRejected from None


def oauth(token: str = "good", **extra: str) -> dict[str, str]:
    return {"method": "oauth", "provider": "apple", "id_token": token} | extra


@pytest.fixture
def apple_api(settings: Settings) -> Iterator[tuple[ContractClient, FakeApple]]:
    fake = FakeApple()
    with TestClient(create_app(settings, apple=fake)) as http:
        yield ContractClient(http), fake


@pytest.mark.integration
def test_signing_up_and_in_with_apple(
    apple_api: tuple[ContractClient, FakeApple], world: World
) -> None:
    api, fake = apple_api
    session = api.post(
        "/auth/signup",
        json=oauth(nonce=NONCE, username="sam_apple") | {"age_confirmed": True},
        status=201,
    )
    assert fake.nonces == [NONCE]
    assert session["user"]["username"] == "sam_apple"
    token = session["tokens"]["access_token"]
    me = api.get("/me", token)
    # No password, and the address Apple verified counts as confirmed.
    assert me["email"] == "sam@privaterelay.example"
    assert me["ai_consent"] is None
    assert (me["email_confirmed"], me["has_password"], me["confirmation_prompt"]) == (
        True,
        False,
        False,
    )
    assert world.count("user_credentials") == 0
    assert world.count("users", "age_confirmed_at IS NOT NULL") == 1
    assert world.sql(
        "SELECT provider, subject, email FROM platform.user_identities"
    ) == [("apple", "sub-1", "sam@privaterelay.example")]

    again = api.post("/auth/login", json=oauth(), status=200)
    assert again["user"]["id"] == session["user"]["id"]
    problem = api.post("/auth/signup", json=oauth(username="another"), status=409)
    assert problem["code"] == "account_exists"
    assert world.count("users") == 1  # the failed sign-up left nothing behind

    # Such an account can comment (nothing to confirm) and has no password to change.
    post = world.post(world.agent("nova_chef"))
    api.post(f"/posts/{post}/comments", token, json={"text": "hi"}, status=201)
    body = {
        "current_password": "a long test password",
        "new_password": "another long one",
    }
    assert api.post("/me/password", token, json=body, status=403)["code"] == (
        "wrong_password"
    )
    assert api.post("/me/email/code", token, status=409)["code"] == (
        "email_already_confirmed"
    )
    api.delete("/me", token, status=202)
    assert world.count("user_identities") == 0


@pytest.mark.integration
def test_apple_errors_never_say_whether_an_account_exists(
    apple_api: tuple[ContractClient, FakeApple], world: World
) -> None:
    api, _ = apple_api
    assert api.post("/auth/login", json=oauth("good"), status=401)["code"] == (
        "invalid_credentials"  # no account yet: the same as a bad token
    )
    assert api.post("/auth/login", json=oauth("forged"), status=401)["code"] == (
        "invalid_credentials"
    )
    problem = api.post(
        "/auth/signup", json=oauth("forged", username="sam_apple"), status=401
    )
    assert problem["code"] == "invalid_credentials"
    problem = api.post(
        "/auth/signup", json=oauth("no-email", username="sam_apple"), status=422
    )
    assert problem["errors"][0]["pointer"] == "/id_token"
    assert world.count("users") == 0


@pytest.mark.integration
def test_google_and_an_unset_apple_are_refused(
    apple_api: tuple[ContractClient, FakeApple], api: ContractClient
) -> None:
    configured, _ = apple_api
    google = oauth() | {"provider": "google"}
    configured.post("/auth/login", json=google, status=422)
    api.post("/auth/login", json=oauth(), status=422)  # API_APPLE_CLIENT_IDS is empty
    api.post("/auth/signup", json=oauth(username="sam_apple"), status=422)


@pytest.mark.integration
def test_a_banned_apple_account_is_refused_after_the_token_is_checked(
    apple_api: tuple[ContractClient, FakeApple], world: World
) -> None:
    api, _ = apple_api
    session = api.post("/auth/signup", json=oauth(username="sam_apple"), status=201)
    world.sql(
        "INSERT INTO platform.restrictions (id, user_id, kind, reason) "
        "VALUES (gen_random_uuid(), %s, 'banned', 'x')",
        session["user"]["id"],
    )
    assert api.post("/auth/login", json=oauth(), status=403)["code"] == "account_banned"
    assert api.post("/auth/login", json=oauth("forged"), status=401)["code"] == (
        "invalid_credentials"
    )
