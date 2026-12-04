"""A small HTTPS client for media providers (standard library only).

It says whether a request that failed can have reached the provider, because sending it
again could pay twice. The key is only read when its header is written.
"""

import asyncio
import http.client
import json
import os
import ssl
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urljoin, urlsplit

from pydantic import SecretStr

TIMEOUT_S = 60.0
DOWNLOAD_TIMEOUT_S = 600.0
MAX_ANSWER_BYTES = 5_000_000
MAX_REDIRECTS = 3
USER_AGENT = "genai-social-agents"


class NotSent(Exception):
    """The request definitely didn't reach the server."""


class NoAnswer(Exception):
    """The request may have reached the server, but there's no usable answer."""


class DownloadFailed(Exception):
    def __init__(self, message: str, *, transient: bool) -> None:
        super().__init__(message)
        self.transient = transient


@dataclass(frozen=True)
class Auth:
    scheme: str
    """E.g. "Bearer"."""
    key: SecretStr


@dataclass(frozen=True)
class Answer:
    status: int
    body: bytes = field(repr=False)
    headers: Mapping[str, str] = field(default_factory=dict)
    """Names in lower case."""

    def json(self) -> dict[str, Any]:
        """Empty if the body isn't a JSON object."""
        try:
            data = json.loads(self.body)
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}


class Http(Protocol):
    async def request(
        self,
        method: str,
        url: str,
        auth: Auth,
        *,
        body: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Answer:
        """Never follows redirects. Raises NotSent or NoAnswer."""
        ...

    async def download(
        self, url: str, to: Path, *, hosts: tuple[str, ...], max_bytes: int
    ) -> None:
        """Without any key, and only from `hosts`. Raises DownloadFailed."""
        ...


def is_allowed(url: str, hosts: tuple[str, ...]) -> bool:
    """Whether it's an https URL on one of these hosts or their subdomains."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return (
        parts.scheme == "https"
        and port in (None, 443)
        and not parts.username
        and any(host == allowed or host.endswith(f".{allowed}") for allowed in hosts)
    )


@contextmanager
def _connected(url: str, timeout: float) -> Iterator[tuple[Any, str]]:
    """A connection to the URL's host, and what to ask it for."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise NotSent("not an https URL")
    connection = http.client.HTTPSConnection(
        parts.hostname, 443, timeout=timeout, context=ssl.create_default_context()
    )
    try:
        try:
            connection.connect()
        except OSError as exc:
            raise NotSent(f"{parts.hostname}: {type(exc).__name__}") from None
        yield (
            connection,
            (parts.path or "/") + (f"?{parts.query}" if parts.query else ""),
        )
    finally:
        connection.close()


def send(
    method: str, url: str, headers: Mapping[str, str], content: bytes | None
) -> Answer:
    """One request with only these headers: for signing in. Raises NotSent or
    NoAnswer."""
    return _request(method, url, None, content, headers)


def _authorize(connection: Any, auth: Auth) -> None:
    connection.putheader(
        "Authorization", f"{auth.scheme} {auth.key.get_secret_value()}"
    )


def _request(
    method: str,
    url: str,
    auth: Auth | None,
    body: bytes | None,
    headers: Mapping[str, str],
) -> Answer:
    with _connected(url, TIMEOUT_S) as (connection, target):
        problem = ""
        try:
            connection.putrequest(method, target)
            if auth:
                _authorize(connection, auth)
            connection.putheader("User-Agent", USER_AGENT)
            for name, value in headers.items():
                connection.putheader(name, value)
            if body is not None:
                if "content-type" not in {name.lower() for name in headers}:
                    connection.putheader("Content-Type", "application/json")
                connection.putheader("Content-Length", str(len(body)))
            connection.endheaders(body)
            response = connection.getresponse()
            content = response.read(MAX_ANSWER_BYTES + 1)
            if len(content) <= MAX_ANSWER_BYTES:
                names = {n.lower(): v for n, v in response.getheaders()}
                return Answer(response.status, content, names)
            problem = "the answer is too large"
        except (OSError, http.client.HTTPException, ValueError) as exc:
            problem = type(exc).__name__  # its message could contain the key
        # Outside the except block, so that the exception isn't attached.
        raise NoAnswer(problem)


def _download(
    url: str, to: Path, hosts: tuple[str, ...], max_bytes: int, auth: Auth | None
) -> None:
    signed_in_to = urlsplit(url).hostname
    """The only host that gets the key: never one it redirects to."""
    deadline = time.monotonic() + DOWNLOAD_TIMEOUT_S
    for _ in range(MAX_REDIRECTS + 1):
        if not is_allowed(url, hosts):
            host = urlsplit(url).hostname
            raise DownloadFailed(f"{host} isn't an allowed host", transient=False)
        try:
            with _connected(url, TIMEOUT_S) as (connection, target):
                if auth and urlsplit(url).hostname == signed_in_to:
                    connection.putrequest("GET", target)
                    _authorize(connection, auth)
                    connection.putheader("User-Agent", USER_AGENT)
                    connection.endheaders()
                else:
                    headers = {"User-Agent": USER_AGENT}
                    connection.request("GET", target, headers=headers)
                response = connection.getresponse()
                location = response.getheader("Location")
                if response.status in (301, 302, 303, 307, 308) and location:
                    url = urljoin(url, location)
                    continue
                if response.status != 200:
                    raise DownloadFailed(
                        f"HTTP {response.status}",
                        transient=response.status >= 500 or response.status == 429,
                    )
                _save(response, to, deadline, max_bytes)
                return
        except (OSError, http.client.HTTPException, ValueError, NotSent) as exc:
            raise DownloadFailed(type(exc).__name__, transient=True) from None
    raise DownloadFailed("too many redirects", transient=False)


def _save(
    response: http.client.HTTPResponse, to: Path, deadline: float, max_bytes: int
) -> None:
    expected = response.getheader("Content-Length")
    size = 0
    with to.open("wb") as file:
        while chunk := response.read(1_048_576):
            size += len(chunk)
            if size > max_bytes:
                raise DownloadFailed("the file is too large", transient=False)
            if time.monotonic() > deadline:
                raise DownloadFailed("the download took too long", transient=True)
            file.write(chunk)
        file.flush()
        os.fsync(file.fileno())
    if not size or (expected and expected.isdigit() and int(expected) != size):
        raise DownloadFailed("the download is incomplete", transient=True)


class HttpsClient:
    async def request(
        self,
        method: str,
        url: str,
        auth: Auth,
        *,
        body: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Answer:
        content = None if body is None else json.dumps(body).encode()
        return await asyncio.to_thread(
            _request, method, url, auth, content, headers or {}
        )

    async def download(
        self,
        url: str,
        to: Path,
        *,
        hosts: tuple[str, ...],
        max_bytes: int,
        auth: Auth | None = None,
    ) -> None:
        """`auth` is only sent to the URL's own host."""
        await asyncio.to_thread(_download, url, to, hosts, max_bytes, auth)
