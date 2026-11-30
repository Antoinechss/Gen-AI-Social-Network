"""The fetch tool: which URLs are allowed, and how pages are fetched and read. No
network: `get` is replaced, and so is DNS."""

import asyncio
import gzip
import http.client
import io
import socket
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import SplitResult

import pytest

from genai_social.agents.tools.fetch import (
    FetchedPage,
    FetchFailed,
    Link,
    allowed_domains,
    check_url,
)
from genai_social.web import fetcher
from genai_social.web.fetcher import (
    MAX_BYTES,
    MAX_REDIRECTS,
    ROBOTS_TTL_S,
    HttpPageFetcher,
    RawResponse,
    public_addresses,
)
from genai_social.web.html import read_html

DOMAINS = ("nasa.gov", "esa.int")
BODY = "<main><p>" + "Webb saw carbon dioxide. " * 20 + "</p></main>"
HTML = {"content-type": "text/html; charset=utf-8"}

# --- Allowed URLs ---


def test_only_domains_can_be_sources() -> None:
    sources = (" NASA.gov ", "esa.int", "usda_fooddata", "localhost", "127.0.0.1")
    assert allowed_domains(sources) == ("nasa.gov", "esa.int")
    for bad in ("", "gov", "nasa.gov/path", "https://nasa.gov", "*.gov", "-a.gov"):
        assert allowed_domains((bad,)) == (), bad


@pytest.mark.parametrize(
    "url",
    [
        "https://nasa.gov",
        "https://science.nasa.gov/webb?page=2#top",
        "https://WWW.NASA.GOV:443/",
    ],
)
def test_domains_and_their_subdomains_are_allowed(url: str) -> None:
    check_url(url, DOMAINS)


@pytest.mark.parametrize(
    "url",
    [
        "http://nasa.gov/",
        "ftp://nasa.gov/",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "//nasa.gov/",
        "nasa.gov",
        "",
        "https://",
        "https://nasa.gov:8443/",
        "https://nasa.gov:99999/",
        "https://example.com/",
        "https://evilnasa.gov/",
        "https://nasa.gov.evil.example/",
        "https://evil.example/nasa.gov",
        "https://evil.example?nasa.gov",
        "https://evil.example#.nasa.gov",
        "https://nasa.gov@evil.example/",
        "https://user:pass@nasa.gov/",
        "https://evil.example\\@nasa.gov/",
        "https://127.0.0.1/",
        "https://169.254.169.254/latest/meta-data/",
        "https://[::1]/",
        "https://[broken/",
        "https://nasa.gov /",
        "https://nasa.gov/\r\nHost: evil.example",
        "https://nasа.gov/",  # a Cyrillic letter
    ],
)
def test_other_urls_are_refused(url: str) -> None:
    with pytest.raises(FetchFailed):
        check_url(url, DOMAINS)


# --- Fetching ---

Responses = dict[str, RawResponse | Exception]


def page(body: str = BODY, **headers: str) -> RawResponse:
    return RawResponse(200, HTML | headers, body.encode())


def redirect(to: str, status: int = 302) -> RawResponse:
    return RawResponse(status, {"location": to}, b"")


class Web:
    """Scripted responses by URL; robots.txt doesn't exist unless given."""

    def __init__(self, responses: Responses) -> None:
        self.responses = responses
        self.requested: list[str] = []
        self.now = 0.0
        self.fetcher = HttpPageFetcher(self.get, clock=lambda: self.now)

    def get(self, parts: SplitResult) -> RawResponse:
        url = parts.geturl()
        self.requested.append(url)
        response = self.responses.get(url, RawResponse(404, {}, b""))
        if isinstance(response, Exception):
            raise response
        return response

    def fetch(self, url: str) -> FetchedPage:
        return asyncio.run(self.fetcher.fetch(url, DOMAINS))

    @property
    def pages(self) -> list[str]:
        return [url for url in self.requested if not url.endswith("/robots.txt")]


def test_fetches_readable_text() -> None:
    web = Web({"https://nasa.gov/webb": page("<title>Webb</title>" + BODY)})
    result = web.fetch("https://nasa.gov/webb")
    assert (result.url, result.title) == ("https://nasa.gov/webb", "Webb")
    assert result.text.startswith("Webb saw carbon dioxide.")


def test_allowed_redirects_are_followed_to_the_final_url() -> None:
    web = Web(
        {
            "https://nasa.gov/old": redirect("/new", 301),
            "https://nasa.gov/new": redirect("https://science.nasa.gov/webb"),
            "https://science.nasa.gov/webb": page(),
        }
    )
    assert web.fetch("https://nasa.gov/old").url == "https://science.nasa.gov/webb"


@pytest.mark.parametrize(
    "target",
    [
        "https://evil.example/",
        "http://nasa.gov/webb",
        "https://169.254.169.254/latest/meta-data/",
        "//evil.example/",
        "file:///etc/passwd",
    ],
)
def test_redirects_cannot_leave_the_allowed_domains(target: str) -> None:
    web = Web({"https://nasa.gov/webb": redirect(target), target: page()})
    with pytest.raises(FetchFailed):
        web.fetch("https://nasa.gov/webb")
    assert web.pages == ["https://nasa.gov/webb"]  # the target was never requested


def test_redirect_loops_stop() -> None:
    web = Web({"https://nasa.gov/a": redirect("https://nasa.gov/a")})
    with pytest.raises(FetchFailed, match="too many redirects"):
        web.fetch("https://nasa.gov/a")
    assert len(web.pages) == MAX_REDIRECTS + 1


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        (RawResponse(404, HTML, b"gone"), "HTTP 404"),
        (RawResponse(503, HTML, b""), "HTTP 503"),
        (RawResponse(302, {}, b""), "HTTP 302"),
        (RawResponse(200, {"content-type": "application/pdf"}, b"x" * 999), "pdf"),
        (RawResponse(200, {}, b"x" * 999), "unknown type"),
        (page("<p>Please enable JavaScript.</p>"), "no readable text"),
        (FetchFailed("nasa.gov: TimeoutError"), "TimeoutError"),
    ],
)
def test_anything_but_a_readable_page_fails_with_a_reason(
    response: RawResponse | Exception, reason: str
) -> None:
    with pytest.raises(FetchFailed, match=reason):
        Web({"https://nasa.gov/x": response}).fetch("https://nasa.gov/x")


def test_plain_text_and_other_charsets_are_read() -> None:
    text = "Température élevée. " * 20
    for charset, encoded in (
        ("latin-1", text.encode("latin-1")),
        ("not-a-charset", text.encode()),
    ):
        headers = {"content-type": f'text/plain; charset="{charset}"'}
        web = Web({"https://esa.int/t": RawResponse(200, headers, encoded)})
        assert web.fetch("https://esa.int/t").text == text.strip()


# --- robots.txt ---


def robots(text: str, status: int = 200) -> RawResponse:
    return RawResponse(status, {"content-type": "text/plain"}, text.encode())


def test_robots_txt_is_respected_on_every_host() -> None:
    web = Web(
        {
            "https://nasa.gov/robots.txt": robots("User-agent: *\nDisallow: /private"),
            "https://nasa.gov/private/x": page(),
            "https://nasa.gov/moved": redirect("https://esa.int/x"),
            "https://esa.int/robots.txt": robots("User-agent: *\nDisallow: /"),
            "https://nasa.gov/public": page(),
        }
    )
    for url in ("https://nasa.gov/private/x", "https://nasa.gov/moved"):
        with pytest.raises(FetchFailed, match="robots.txt doesn't allow"):
            web.fetch(url)
    assert web.pages == ["https://nasa.gov/moved"]
    assert web.fetch("https://nasa.gov/public").text


def test_without_readable_robots_txt_rules_the_page_is_not_fetched() -> None:
    for answer in (robots("", 503), FetchFailed("nasa.gov: TimeoutError")):
        web = Web({"https://nasa.gov/robots.txt": answer, "https://nasa.gov/x": page()})
        with pytest.raises(FetchFailed):
            web.fetch("https://nasa.gov/x")
        assert web.pages == []


def test_robots_txt_is_kept_for_an_hour() -> None:
    web = Web({"https://nasa.gov/x": page()})
    for now in (0.0, ROBOTS_TTL_S - 1, ROBOTS_TTL_S + 1):
        web.now = now
        web.fetch("https://nasa.gov/x")
    assert web.requested.count("https://nasa.gov/robots.txt") == 2


# --- Network ---


def resolve_to(*addresses: str) -> Callable[..., Any]:
    def getaddrinfo(*_: Any, **__: Any) -> list[Any]:
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, 443)) for a in addresses
        ]

    return getaddrinfo


@pytest.mark.parametrize(
    "addresses",
    [
        ("127.0.0.1",),
        ("10.0.0.5",),
        ("192.168.1.10",),
        ("169.254.169.254",),
        ("0.0.0.0",),
        ("::1",),
        ("fe80::1%en0",),
        ("::ffff:127.0.0.1",),
        ("8.8.8.8", "10.0.0.5"),
    ],
    ids=str,
)
def test_only_public_addresses_are_contacted(
    addresses: tuple[str, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", resolve_to(*addresses))
    with pytest.raises(FetchFailed, match="isn't a public address"):
        public_addresses("nasa.gov")


def test_hosts_that_do_not_exist_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    def unknown(*_: Any, **__: Any) -> Any:
        raise socket.gaierror("unknown")

    monkeypatch.setattr(socket, "getaddrinfo", unknown)
    with pytest.raises(FetchFailed, match="can't be found"):
        public_addresses("nasa.gov")


def test_the_checked_address_is_the_one_contacted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DNS is only asked once, so it can't answer differently the second time."""
    lookups: list[str] = []
    contacted: list[Any] = []

    def getaddrinfo(host: str, *_: Any, **__: Any) -> Any:
        lookups.append(host)
        return resolve_to("8.8.8.8")()

    def connect(address: Any, *_: Any, **__: Any) -> Any:
        contacted.append(address)
        raise TimeoutError

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(socket, "create_connection", connect)
    with pytest.raises(FetchFailed, match="nasa.gov: TimeoutError"):
        fetcher.https_get(check_url("https://nasa.gov/x", DOMAINS))
    assert (lookups, contacted) == (["nasa.gov"], [("8.8.8.8", 443)])


class FakeSocket:
    def __init__(self, data: bytes) -> None:
        self.data = data

    def makefile(self, *_: Any, **__: Any) -> io.BytesIO:
        return io.BytesIO(self.data)


def read_body(
    body: bytes, encoding: str = "identity", seconds_left: float = 60
) -> bytes:
    head = f"HTTP/1.1 200 OK\r\nContent-Encoding: {encoding}\r\n\r\n".encode()
    sock: Any = FakeSocket(head + body)
    response = http.client.HTTPResponse(sock)
    response.begin()
    return fetcher._read(response, time.monotonic() + seconds_left)


def test_bodies_are_limited_even_once_unpacked() -> None:
    assert read_body(b"hello") == b"hello"
    assert read_body(gzip.compress(b"hello"), "gzip") == b"hello"
    bomb = gzip.compress(b"0" * (MAX_BYTES * 3))
    assert len(bomb) < MAX_BYTES
    for body, encoding in ((b"0" * (MAX_BYTES + 1), "identity"), (bomb, "gzip")):
        with pytest.raises(FetchFailed, match="too large"):
            read_body(body, encoding)
    with pytest.raises(FetchFailed, match="unsupported encoding"):
        read_body(b"x", "br")
    with pytest.raises(FetchFailed, match="took too long"):
        read_body(b"x", seconds_left=-1)


# --- Reading HTML ---


def test_menus_scripts_and_footers_are_left_out() -> None:
    result = read_html(
        "https://nasa.gov/a/",
        "<title> Webb\n news </title><nav>Menu <a href='/menu'>Menu</a></nav>"
        "<script>var x = '<p>code</p>';</script><style>p{}</style>"
        "<h1>CO2 &amp; Webb</h1><p>First <b>clear</b> evidence.</p>"
        "<a href='next#part'>Next page</a><a href='http://nasa.gov/'>Not https</a>"
        "<a href='/empty'></a><footer>Contact</footer>",
    )
    assert result.title == "Webb news"
    assert result.text.split("\n")[:2] == ["CO2 & Webb", "First clear evidence."]
    for hidden in ("Menu", "code", "p{}", "Contact"):
        assert hidden not in result.text
    assert result.links == (Link("Next page", "https://nasa.gov/a/next"),)


def test_the_main_content_is_preferred_if_it_has_any() -> None:
    menu = "<div>Suggested searches</div><a href='/menu'>Menu</a>"
    article = "<main><p>" + "word " * 60 + "</p><a href='/more'>More</a></main>"
    result = read_html("https://nasa.gov/", menu + article)
    assert "Suggested searches" not in result.text
    assert [link.text for link in result.links] == ["More", "Menu"]

    empty = read_html("https://nasa.gov/", menu + "<main></main>")
    assert "Suggested searches" in empty.text


def test_broken_html_never_fails() -> None:
    for html in ("<nav><script>", "</nav></p>text", "<a href='https://[x'>bad</a>", ""):
        read_html("https://nasa.gov/", html)
