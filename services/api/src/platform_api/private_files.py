"""Reading a spawn's candidate files from the private bucket (ADR 0041).

With object storage, the looks and voice samples of a spawn are in the private bucket,
which only services/agents writes. This service reads them, for the spawn's owner only,
behind the short-lived links of spawn_links.py (the route is routes/media.py's). Its
credential is read-only: a key that can read and nothing else, which the storage
provider issues. See ADR 0041 for the permission to create and what it can't limit.

Standard library only, as the moderation client is: a signed (AWS Signature V4) GET or
HEAD with urllib, in threads of its own so that a slow store never slows password hashing.
Files are small (images, a few seconds of audio or video), so one is read whole, up to MAX_BYTES.
Nothing here ever logs or returns a key, a signature or the provider's error.
"""

import asyncio
import hashlib
import hmac
import logging
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from urllib.parse import quote, urlsplit

from pydantic import SecretStr

from platform_api.spawn_links import NAME

logger = logging.getLogger(__name__)

MAX_BYTES = 25 * 1024 * 1024
TIMEOUT_S = 10
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
_RANGE = re.compile(r"bytes=\d*-\d*")
"""One range, as players ask for audio and video. Anything else is ignored: the whole
file is sent."""


class StorageUnavailable(Exception):
    """The store failed or couldn't be reached. No detail: it could name the bucket."""


def _hmac(key: bytes, text: str) -> bytes:
    return hmac.new(key, text.encode(), hashlib.sha256).digest()


def authorization(
    *,
    method: str,
    host: str,
    path: str,
    headers: Mapping[str, str],
    access_key_id: str,
    secret_access_key: str,
    region: str,
    amz_date: str,
    service: str = "s3",
) -> str:
    """The `Authorization` header of a request with no query and no body (Signature V4).
    `headers` are the ones to sign besides `host`, with `x-amz-content-sha256` and
    `x-amz-date` among them; names lowercase. `path` is already encoded."""
    signed = {"host": host, **headers}
    names = sorted(signed)
    canonical = "\n".join(
        [
            method,
            path,
            "",  # the query
            "".join(f"{name}:{signed[name].strip()}\n" for name in names),
            ";".join(names),
            signed.get("x-amz-content-sha256", EMPTY_SHA256),
        ]
    )
    day = amz_date[:8]
    scope = f"{day}/{region}/{service}/aws4_request"
    to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            scope,
            hashlib.sha256(canonical.encode()).hexdigest(),
        ]
    )
    key = _hmac(
        _hmac(_hmac(_hmac(f"AWS4{secret_access_key}".encode(), day), region), service),
        "aws4_request",
    )
    signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
    return (
        f"AWS4-HMAC-SHA256 Credential={access_key_id}/{scope}, "
        f"SignedHeaders={';'.join(names)}, Signature={signature}"
    )


@dataclass(frozen=True)
class PrivateFile:
    status: int
    """200, 206 (a range) or 416 (a range past the end)."""
    body: bytes
    content_range: str | None
    etag: str | None


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None  # the signature must only ever go to the configured server


@dataclass(frozen=True)
class PrivateFiles:
    endpoint: str
    region: str
    bucket: str
    prefix: str
    access_key_id: SecretStr
    secret_access_key: SecretStr
    timeout_s: float = TIMEOUT_S
    clock: Callable[[], float] = time.time
    threads: ThreadPoolExecutor | None = None

    def __post_init__(self) -> None:
        parts = urlsplit(self.endpoint)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ValueError("the storage endpoint must be an http(s) address")
        if self.threads is None:
            object.__setattr__(
                self, "threads", ThreadPoolExecutor(4, thread_name_prefix="spawn-files")
            )

    def _request(
        self, name: str, method: str, byte_range: str | None
    ) -> urllib.request.Request:
        assert NAME.fullmatch(
            name
        )  # the route checked it: nothing else is ever asked for
        host = urlsplit(self.endpoint).netloc
        path = "/" + quote(f"{self.bucket}/{self.prefix}{name}", safe="/-_.~")
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(self.clock()))
        signed = {"x-amz-content-sha256": EMPTY_SHA256, "x-amz-date": stamp}
        if byte_range is not None:
            signed["range"] = byte_range
        header = authorization(
            method=method,
            host=host,
            path=path,
            headers=signed,
            access_key_id=self.access_key_id.get_secret_value(),
            secret_access_key=self.secret_access_key.get_secret_value(),
            region=self.region,
            amz_date=stamp,
        )
        base = self.endpoint.rstrip("/")
        return urllib.request.Request(
            base + path, headers={**signed, "Authorization": header}, method=method
        )

    def _fetch(
        self, name: str, method: str, byte_range: str | None
    ) -> PrivateFile | None:
        request = self._request(name, method, byte_range)
        opener = urllib.request.build_opener(_NoRedirects)
        try:
            with opener.open(request, timeout=self.timeout_s) as answer:
                size = int(answer.headers.get("Content-Length", 0))
                if size > MAX_BYTES:
                    raise StorageUnavailable
                body = answer.read(MAX_BYTES + 1) if method == "GET" else b""
                if len(body) > MAX_BYTES:
                    raise StorageUnavailable
                return PrivateFile(
                    answer.status,
                    body,
                    answer.headers.get("Content-Range"),
                    answer.headers.get("ETag"),
                )
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            if error.code == 416:
                return PrivateFile(416, b"", error.headers.get("Content-Range"), None)
            # A refused read (403) is a wrong or too narrow credential, not a missing
            # file: say so in the log, without anything the store answered.
            logger.warning("the private file store answered %s", error.code)
            raise StorageUnavailable from None
        except (OSError, ValueError):  # unreachable, a timeout, a cut connection
            raise StorageUnavailable from None

    async def get(
        self, name: str, *, head: bool = False, byte_range: str | None = None
    ) -> PrivateFile | None:
        """The file, or None if there is none. Raises StorageUnavailable."""
        if byte_range is not None and not _RANGE.fullmatch(byte_range):
            byte_range = None
        try:
            return await asyncio.wait_for(
                asyncio.get_running_loop().run_in_executor(
                    self.threads,
                    self._fetch,
                    name,
                    "HEAD" if head else "GET",
                    byte_range,
                ),
                self.timeout_s + 1,
            )
        except TimeoutError:
            raise StorageUnavailable from None
