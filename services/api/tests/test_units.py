"""Settings, rate limits, tokens and passwords, without a database."""

import asyncio
from uuid import uuid4

import jwt
import pytest
from pydantic import SecretStr

from platform_api.app import create_app
from platform_api.problems import Problem
from platform_api.rate_limit import LIMITS, MAX_TRACKED, WINDOW_S, RateLimiter
from platform_api.security import AccessTokens, Identity, Passwords
from platform_api.settings import InvalidConfiguration, Settings

# --- Settings ---


@pytest.mark.parametrize("secret", [None, "too-short-to-be-safe"])
def test_the_app_needs_a_long_secret_to_start(secret: str | None) -> None:
    settings = Settings(jwt_secret=SecretStr(secret) if secret else None)
    with pytest.raises(InvalidConfiguration, match="API_JWT_SECRET") as error:
        create_app(settings)
    leaked = secret is not None and secret in str(error.value)
    assert not leaked


def test_an_empty_variable_counts_as_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_JWT_SECRET", "")
    missing = Settings().jwt_secret is None
    assert missing


def test_settings_never_show_the_secret() -> None:
    secret = "s" * 40
    settings = Settings(jwt_secret=SecretStr(secret))
    leaked = secret in repr(settings) or secret in settings.model_dump_json()
    assert not leaked


# --- Rate limits ---


def test_limits_apply_per_caller_and_operation_and_reset() -> None:
    now = 1000.0
    limiter = RateLimiter(clock=lambda: now)
    for _ in range(LIMITS["login"]):
        limiter.hit("login", "a")
    now += 20.5
    with pytest.raises(Problem) as error:
        limiter.hit("login", "a")
    assert error.value.status == 429
    assert error.value.headers == {"Retry-After": "40"}
    limiter.hit("login", "b")
    limiter.hit("signup", "a")
    now += WINDOW_S
    limiter.hit("login", "a")


def test_finished_windows_are_forgotten() -> None:
    now = 0.0
    limiter = RateLimiter(clock=lambda: now)
    for n in range(MAX_TRACKED):
        limiter.hit("login", str(n))
    now += WINDOW_S
    limiter.hit("login", "new")
    assert len(limiter._windows) == 1


# --- Tokens and passwords ---


def test_access_tokens_reject_other_algorithms_issuers_and_kinds() -> None:
    secret = SecretStr("x" * 64)  # long enough for HS512 below
    tokens = AccessTokens(secret)
    identity = Identity("user", uuid4())
    assert tokens.read(tokens.issue(identity, 60)) == identity

    valid = {"iss": "platform-api", "sub": str(uuid4()), "kind": "user"}
    valid["exp"] = 9_999_999_999  # type: ignore[assignment]
    key = secret.get_secret_value()
    forged = [
        jwt.encode(valid, None, algorithm="none"),  # type: ignore[arg-type]
        jwt.encode(valid, key, algorithm="HS512"),
        jwt.encode(valid | {"iss": "someone-else"}, key, algorithm="HS256"),
        jwt.encode(valid | {"kind": "admin"}, key, algorithm="HS256"),
        jwt.encode(valid | {"sub": "not-a-uuid"}, key, algorithm="HS256"),
        jwt.encode(
            {k: v for k, v in valid.items() if k != "exp"}, key, algorithm="HS256"
        ),
    ]
    for token in forged:
        with pytest.raises(Problem) as error:
            tokens.read(token)
        assert error.value.code == "invalid_token"
        # The original error isn't attached: its traceback would hold the secret.
        assert error.value.__context__ is None


def test_passwords_are_salted_and_unknown_accounts_never_match() -> None:
    async def scenario() -> None:
        passwords = Passwords()
        password = SecretStr("a long test password")
        first, second = await passwords.hash(password), await passwords.hash(password)
        assert first != second
        assert await passwords.verify(first, password)
        assert not await passwords.verify(first, SecretStr("something else"))
        assert not await passwords.verify(None, password)
        assert not await passwords.verify("not a hash", password)

    asyncio.run(scenario())
