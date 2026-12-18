"""Password hashing, access tokens (JWT) and refresh tokens."""

import asyncio
import hashlib
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from pydantic import SecretStr

from platform_api.problems import Problem, invalid_token, unauthorized

ISSUER = "platform-api"
ALGORITHM = "HS256"

Kind = Literal["anonymous", "user"]


class Passwords:
    """argon2id, in worker threads. Each hash takes tens of milliseconds and about
    64 MiB, so only a few run at once."""

    def __init__(self, concurrency: int = 4) -> None:
        self._hasher = PasswordHasher()
        self._slots = asyncio.Semaphore(concurrency)
        self._decoy = self._hasher.hash(secrets.token_hex())

    async def hash(self, password: SecretStr) -> str:
        async with self._slots:
            return await asyncio.to_thread(
                lambda: self._hasher.hash(password.get_secret_value())
            )

    async def verify(self, password_hash: str | None, password: SecretStr) -> bool:
        """Takes as long without a hash (unknown account), so timing reveals nothing."""
        async with self._slots:
            matches = await asyncio.to_thread(
                self._matches, password_hash or self._decoy, password
            )
        return matches and password_hash is not None

    def _matches(self, password_hash: str, password: SecretStr) -> bool:
        try:
            return self._hasher.verify(password_hash, password.get_secret_value())
        except (VerificationError, InvalidHashError):
            return False


@dataclass(frozen=True)
class Identity:
    """Who a token belongs to: a user, or an anonymous device."""

    kind: Kind
    id: UUID
    issued_at: float = field(default=0.0, compare=False)
    """When the access token was issued, to the microsecond (0 for an identity made here,
    not read from a token). A password change refuses tokens issued before it (ADR 0060)."""


class AccessTokens:
    def __init__(self, secret: SecretStr) -> None:
        self._secret = secret

    def issue(self, identity: Identity, ttl_s: int) -> str:
        now = datetime.now(UTC)
        claims = {
            "iss": ISSUER,
            "sub": str(identity.id),
            "kind": identity.kind,
            "iat": now,
            "exp": now + timedelta(seconds=ttl_s),
            "jti": uuid4().hex,
            "at": now.timestamp(),  # `iat` is whole seconds
        }
        return jwt.encode(claims, self._secret.get_secret_value(), algorithm=ALGORITHM)

    def read(self, token: str) -> Identity:
        """Raises a 401 Problem unless the token is valid and current."""
        # Raised outside `except`, so the original error isn't attached.
        result = self._decode(token)
        if isinstance(result, Problem):
            raise result
        return result

    def _decode(self, token: str) -> Identity | Problem:
        try:
            claims = jwt.decode(
                token,
                self._secret.get_secret_value(),
                algorithms=[ALGORITHM],
                issuer=ISSUER,
                options={"require": ["exp", "sub", "iss"]},
            )
            kind = claims.get("kind")
            if kind not in ("anonymous", "user"):
                return invalid_token()
            at = float(claims.get("at", claims.get("iat", 0)))
            return Identity(kind, UUID(claims["sub"]), at)
        except jwt.ExpiredSignatureError:
            return unauthorized(
                "token_expired",
                "Access token expired",
                "Refresh the session with POST /auth/refresh.",
            )
        except (jwt.InvalidTokenError, ValueError):
            return invalid_token()


def new_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def refresh_token_hash(token: SecretStr) -> bytes:
    """Fast on purpose: refresh tokens are random, so can't be guessed like passwords."""
    # surrogatepass: any JSON string may be sent, and must simply not match.
    return hashlib.sha256(
        token.get_secret_value().encode(errors="surrogatepass")
    ).digest()
