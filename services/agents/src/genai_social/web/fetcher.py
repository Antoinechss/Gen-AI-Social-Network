"""HttpPageFetcher: HTTPS pages from allowed domains, robots.txt permitting.

Pages are untrusted. Every hop is checked against the allowed domains, only public
addresses are contacted (the address that was checked is the one used, so DNS can't be
switched in between), and time, size and redirects are limited. No cookies, no keys.
"""

import asyncio
import http.client
import ipaddress
import socket
import ssl
import time
import zlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from urllib.parse import SplitResult, urljoin
from urllib.robotparser import RobotFileParser

from genai_social.agents.tools.fetch import FetchedPage, FetchFailed, check_url
from genai_social.web.html import read_html

USER_AGENT = "Mozilla/5.0 (compatible; ResearchFetcher/1.0)"
ROBOT_NAME = "ResearchFetcher"
CONNECT_TIMEOUT_S = 8.0
TOTAL_TIMEOUT_S = 20.0
MAX_BYTES = 3_000_000
MAX_REDIRECTS = 4
MIN_TEXT_LENGTH = 200
"""Shorter pages are usually empty shells that need JavaScript."""
ROBOTS_TTL_S = 3600.0
REDIRECTS = frozenset({301, 302, 303, 307, 308})


@dataclass(frozen=True)
class RawResponse:
    status: int
    headers: Mapping[str, str]
    """Lower-case names."""
    body: bytes


Get = Callable[[SplitResult], RawResponse]


def public_addresses(host: str) -> list[str]:
    """The host's addresses. Raises FetchFailed if any of them isn't public."""
    try:
        found = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        found = []
    addresses = list(dict.fromkeys(str(entry[4][0]) for entry in found))
    if not addresses:
        raise FetchFailed(f"{host} can't be found")
    if not all(ipaddress.ip_address(a.split("%")[0]).is_global for a in addresses):
        raise FetchFailed(f"{host} isn't a public address")
    return addresses


class _PinnedConnection(http.client.HTTPSConnection):
    """Connects to one given address, and checks the certificate of the real host."""

    def __init__(self, host: str, address: str, context: ssl.SSLContext) -> None:
        super().__init__(host, 443, timeout=CONNECT_TIMEOUT_S, context=context)
        self._address = address
        self._tls = context

    def connect(self) -> None:
        plain = socket.create_connection((self._address, 443), CONNECT_TIMEOUT_S)
        try:
            self.sock = self._tls.wrap_socket(plain, server_hostname=self.host)
        except BaseException:
            plain.close()
            raise


def _read(response: http.client.HTTPResponse, deadline: float) -> bytes:
    body = bytearray()
    while chunk := response.read1(65_536):
        body += chunk
        if len(body) > MAX_BYTES:
            raise FetchFailed("the page is too large")
        if time.monotonic() > deadline:
            raise FetchFailed("the page took too long")
    encoding = response.getheader("Content-Encoding", "identity").lower()
    if encoding == "identity":
        return bytes(body)
    if encoding != "gzip":
        raise FetchFailed(f"unsupported encoding {encoding[:20]!r}")
    unpacked = zlib.decompressobj(31).decompress(bytes(body), MAX_BYTES + 1)
    if len(unpacked) > MAX_BYTES:
        raise FetchFailed("the page is too large")
    return unpacked


def https_get(parts: SplitResult) -> RawResponse:
    """One GET request, without following redirects (blocking)."""
    host = (parts.hostname or "").lower()
    target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,text/plain",
        "Accept-Encoding": "identity",
    }
    deadline = time.monotonic() + TOTAL_TIMEOUT_S
    problem = "no address answered"
    for address in public_addresses(host):
        if time.monotonic() > deadline:
            break
        connection = _PinnedConnection(host, address, ssl.create_default_context())
        try:
            connection.request("GET", target, headers=headers)
            response = connection.getresponse()
            return RawResponse(
                response.status,
                {name.lower(): value for name, value in response.getheaders()},
                _read(response, deadline),
            )
        except (OSError, http.client.HTTPException, zlib.error) as exc:
            problem = type(exc).__name__
        finally:
            connection.close()
    raise FetchFailed(f"{host}: {problem}")


class HttpPageFetcher:
    def __init__(
        self, get: Get = https_get, clock: Callable[[], float] = time.monotonic
    ) -> None:
        """`get` replaces the network in tests."""
        self._get = get
        self._clock = clock
        self._robots: dict[str, tuple[float, RobotFileParser]] = {}

    async def fetch(self, url: str, domains: tuple[str, ...]) -> FetchedPage:
        final, response = await self._follow(url, domains, check_robots=True)
        if response.status != 200:
            raise FetchFailed(f"HTTP {response.status}")
        content_type = response.headers.get("content-type", "")
        kind, _, parameters = content_type.partition(";")
        kind = kind.strip().lower()
        if kind not in ("text/html", "text/plain"):
            raise FetchFailed(f"not a text page ({kind[:40] or 'unknown type'})")
        text = _decode(response.body, parameters)
        page = (
            read_html(final, text)
            if kind == "text/html"
            else FetchedPage(final, "", text.strip())
        )
        if len(page.text) < MIN_TEXT_LENGTH:
            raise FetchFailed("the page has no readable text")
        return page

    async def _follow(
        self, url: str, domains: tuple[str, ...], *, check_robots: bool
    ) -> tuple[str, RawResponse]:
        """Follow redirects, checking every hop."""
        for _ in range(MAX_REDIRECTS + 1):
            parts = check_url(url, domains)
            if check_robots and not await self._allowed_by_robots(parts, domains):
                raise FetchFailed("robots.txt doesn't allow this page")
            response = await asyncio.to_thread(self._get, parts)
            location = response.headers.get("location")
            if response.status not in REDIRECTS or not location:
                return url, response
            try:
                url = urljoin(url, location)
            except ValueError:
                break
        raise FetchFailed("too many redirects, or an invalid one")

    async def _allowed_by_robots(
        self, parts: SplitResult, domains: tuple[str, ...]
    ) -> bool:
        host = (parts.hostname or "").lower()
        expires, rules = self._robots.get(host, (0.0, RobotFileParser()))
        if expires <= self._clock():
            rules = await self._load_robots(host, domains)
            self._robots[host] = (self._clock() + ROBOTS_TTL_S, rules)
        return rules.can_fetch(ROBOT_NAME, parts.geturl())

    async def _load_robots(
        self, host: str, domains: tuple[str, ...]
    ) -> RobotFileParser:
        """No robots.txt (4xx) allows everything. If it can't be read, the page isn't
        fetched."""
        _, response = await self._follow(
            f"https://{host}/robots.txt", domains, check_robots=False
        )
        rules = RobotFileParser()
        if response.status == 200:
            rules.parse(response.body.decode("utf-8", "replace").splitlines())
        elif 400 <= response.status < 500:
            rules.parse([])
        else:
            raise FetchFailed(f"robots.txt: HTTP {response.status}")
        return rules


def _decode(body: bytes, parameters: str) -> str:
    for parameter in parameters.split(";"):
        name, _, value = parameter.strip().partition("=")
        if name.lower() == "charset":
            try:
                return body.decode(value.strip("\"' "), "replace")
            except LookupError:
                break
    return body.decode("utf-8", "replace")
