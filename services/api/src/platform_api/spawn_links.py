"""Short-lived links to a spawn's candidate files (looks, voice samples).

The files are private: nobody but the spawn's owner may see them, and nothing about a
candidate is ever public (ADR 0015's media route, ADR 0040). A link is the file's name, an
expiry and an HMAC of both, minted again on every `GET` of the spawn, so it needs no
token and no lookup, and stops working after `ttl_s` (10 minutes).

The key is derived from the JWT secret with a label of its own, so no new secret is needed.
This module only signs and checks; routes/media.py serves the file. With object storage
this service has no keys to the private bucket: until that is decided (docs/plans/
spawn-wiring.md, ADR 0040) the route answers 404 there.
"""

import base64
import hashlib
import hmac
import re
import time
from collections.abc import Callable
from dataclasses import dataclass

from pydantic import SecretStr

from platform_api.media_files import SCHEME

SPAWN_MEDIA_PATH = "/media/spawn"
NAME = re.compile(r"[0-9a-f-]{36}\.(?:png|jpg|webp|mp3|wav)")
LABEL = b"spawn-file-links"


def spawn_file_name(uri: str) -> str | None:
    """The file name in one of our URIs (`media://<name>`); None for anything else."""
    name = uri.removeprefix(SCHEME)
    return name if name != uri and NAME.fullmatch(name) else None


@dataclass(frozen=True)
class SpawnLinks:
    key: bytes
    ttl_s: int
    clock: Callable[[], float] = time.time

    @classmethod
    def from_secret(cls, secret: SecretStr, ttl_s: int) -> "SpawnLinks":
        key = hmac.new(secret.get_secret_value().encode(), LABEL, hashlib.sha256)
        return cls(key.digest(), ttl_s)

    def _sign(self, name: str, expires: int) -> str:
        mac = hmac.new(self.key, f"{name}.{expires}".encode(), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(mac[:18]).decode()

    def url(self, origin: str, uri: str) -> str | None:
        """A link to the file, or None if `uri` isn't one of our files."""
        name = spawn_file_name(uri)
        if name is None:
            return None
        expires = int(self.clock()) + self.ttl_s
        return (
            f"{origin}{SPAWN_MEDIA_PATH}/{expires}/{self._sign(name, expires)}/{name}"
        )

    def valid(self, expires: int, signature: str, name: str) -> bool:
        return (
            NAME.fullmatch(name) is not None
            and expires > self.clock()
            and hmac.compare_digest(self._sign(name, expires), signature)
        )
