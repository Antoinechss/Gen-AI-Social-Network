"""Sign in with Apple (ADR 0060): checking the ID token the app got from Apple.

Needs no secret and no paid step: the token is signed by Apple, and Apple publishes the
public keys. We check the signature, the issuer, that it was made for our app (the
audience: its bundle id, `API_APPLE_CLIENT_IDS`), that it hasn't expired, and the nonce the
app sent. Revoking the Apple token when an account is deleted, which Apple asks of apps,
needs a signing key from the paid developer account: it comes later.
"""

import asyncio
import hashlib
import hmac
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Protocol

import jwt
from pydantic import SecretStr

ISSUER = "https://appleid.apple.com"
KEYS_URL = "https://appleid.apple.com/auth/keys"
KEYS_TTL_S = 3600


class AppleRejected(Exception):
    """The token isn't valid for this app. Never carries the token or why: callers answer
    `401 invalid_credentials`."""


@dataclass(frozen=True)
class AppleIdentity:
    subject: str
    """Apple's stable id for the person, for this app."""
    email: str | None
    """The address Apple says it verified (possibly a private relay address); None if the
    token has none or doesn't call it verified."""


class AppleVerifier(Protocol):
    async def verify(self, id_token: SecretStr, nonce: str | None) -> AppleIdentity:
        """Raises AppleRejected."""
        ...


def _nonce_matches(claim: object, nonce: str) -> bool:
    """Apple puts in the token the string the app gave it: usually the SHA-256 of the raw
    nonce, in hex (what the app then sends us), sometimes the raw nonce itself."""
    if not isinstance(claim, str):
        return False
    hashed = hashlib.sha256(nonce.encode()).hexdigest()
    return hmac.compare_digest(claim, hashed) or hmac.compare_digest(claim, nonce)


class RemoteAppleVerifier:
    def __init__(
        self,
        audiences: tuple[str, ...],
        keys_url: str = KEYS_URL,
        timeout_s: float = 3.0,
    ) -> None:
        if not audiences:
            raise ValueError("at least one Apple client id is needed")
        self._audiences = list(audiences)
        # Caches the keys for an hour, and fetches again for a key id it doesn't know.
        self._keys = jwt.PyJWKClient(
            keys_url, cache_keys=True, lifespan=KEYS_TTL_S, timeout=timeout_s
        )
        self._threads = ThreadPoolExecutor(2, thread_name_prefix="apple")
        self._timeout = timeout_s

    async def verify(self, id_token: SecretStr, nonce: str | None) -> AppleIdentity:
        try:
            return await asyncio.wait_for(
                asyncio.get_running_loop().run_in_executor(
                    self._threads, self._check, id_token.get_secret_value(), nonce
                ),
                self._timeout + 2,
            )
        except (AppleRejected, TimeoutError):
            pass
        raise AppleRejected  # outside `except`: nothing of the token is attached

    def _check(self, token: str, nonce: str | None) -> AppleIdentity:
        try:
            key = self._keys.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                key.key,
                algorithms=["RS256"],
                audience=self._audiences,
                issuer=ISSUER,
                options={"require": ["exp", "iat", "sub", "iss", "aud"]},
            )
        except (jwt.PyJWTError, ValueError, OSError):
            raise AppleRejected from None
        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject:
            raise AppleRejected
        if nonce is not None and not _nonce_matches(claims.get("nonce"), nonce):
            raise AppleRejected
        email = claims.get("email")
        verified = claims.get("email_verified") in (True, "true")
        return AppleIdentity(
            subject, email if isinstance(email, str) and email and verified else None
        )
