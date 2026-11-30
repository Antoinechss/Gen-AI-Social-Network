"""The fetch tool: how agents read the web.

A persona can only read https pages on its knowledge_sources domains and their
subdomains. Every URL is checked here, redirects included, wherever it comes from.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import SplitResult, urlsplit

# The last label has letters only, so an IP address is never a domain.
_DOMAIN = re.compile(
    r"(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}"
)


class FetchFailed(Exception):
    """A page couldn't be fetched, or isn't allowed. Says why; safe to show a model."""


@dataclass(frozen=True)
class Link:
    text: str
    url: str


@dataclass(frozen=True)
class FetchedPage:
    url: str
    """Where the page really is, after redirects."""
    title: str
    text: str
    links: tuple[Link, ...] = ()


class PageFetcher(Protocol):
    async def fetch(self, url: str, domains: tuple[str, ...]) -> FetchedPage:
        """The page's readable text. Raises FetchFailed for anything else, including
        URLs (and redirects) outside `domains`."""
        ...


def allowed_domains(knowledge_sources: Iterable[str]) -> tuple[str, ...]:
    """The sources that are domains. Others (e.g. names, in older personas) can't be
    fetched."""
    lowered = (source.strip().lower() for source in knowledge_sources)
    return tuple(source for source in lowered if _DOMAIN.fullmatch(source))


def check_url(url: str, domains: tuple[str, ...]) -> SplitResult:
    """The parsed URL, if it may be fetched. Raises FetchFailed otherwise."""
    if not url.isascii() or any(c.isspace() or not c.isprintable() for c in url):
        raise FetchFailed("not a valid URL")
    try:
        parts = urlsplit(url)
        host, port = (parts.hostname or "").lower(), parts.port
    except ValueError:
        host, port, parts = "", None, urlsplit("")
    if not host:
        raise FetchFailed("not a valid URL")
    if parts.scheme != "https" or port not in (None, 443):
        raise FetchFailed("only https pages on the default port can be fetched")
    if "@" in parts.netloc or "\\" in url:
        raise FetchFailed("not a valid URL")
    if not any(host == domain or host.endswith(f".{domain}") for domain in domains):
        raise FetchFailed(f"{host} is not one of the allowed domains")
    return parts
