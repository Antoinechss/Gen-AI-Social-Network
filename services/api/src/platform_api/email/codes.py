"""Codes and hashes of addresses (ADR 0060).

A code has six digits, so a plain hash of it would fall to a table of a million: it is a
keyed hash (HMAC-SHA256) of user, purpose and code, with a key made from the server's
secret. An address is kept only as a keyed hash too, to count requests.
"""

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from pydantic import SecretStr

CODE_TTL = timedelta(minutes=15)
MAX_TRIES = 5
"""Wrong tries before a code is burned."""


@dataclass(frozen=True)
class EmailKeys:
    code_key: bytes
    address_key: bytes

    @classmethod
    def from_secret(cls, secret: SecretStr) -> "EmailKeys":
        raw = secret.get_secret_value().encode()
        return cls(
            hashlib.sha256(b"email-code|" + raw).digest(),
            hashlib.sha256(b"email-address|" + raw).digest(),
        )

    def code_hash(self, user_id: UUID, purpose: str, code: str) -> bytes:
        message = f"{user_id}|{purpose}|{code}".encode(errors="surrogatepass")
        return hmac.new(self.code_key, message, hashlib.sha256).digest()

    def subject_hash(self, subject: str) -> bytes:
        """Of an address (lower-cased) or a user id: what the limits count by."""
        return hmac.new(
            self.address_key,
            subject.lower().encode(errors="surrogatepass"),
            hashlib.sha256,
        ).digest()


def new_code() -> str:
    return f"{secrets.randbelow(10**6):06d}"
