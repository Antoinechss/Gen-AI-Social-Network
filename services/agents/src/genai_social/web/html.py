"""Readable text, title and links of an HTML page."""

from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin

from genai_social.agents.tools.fetch import FetchedPage, Link

SKIPPED = frozenset(
    [
        "script",
        "style",
        "noscript",
        "template",
        "svg",
        "nav",
        "header",
        "footer",
        "aside",
        "form",
        "button",
        "iframe",
        "select",
    ]
)
BLOCKS = frozenset(
    [
        "p",
        "div",
        "section",
        "article",
        "main",
        "ul",
        "ol",
        "li",
        "table",
        "tr",
        "td",
        "th",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "br",
        "hr",
        "blockquote",
        "figcaption",
        "dt",
        "dd",
        "pre",
    ]
)
MAX_LINK_TEXT = 100
MIN_MAIN_LENGTH = 200
"""Below this, <main> isn't the real content, and the whole page is used."""


class _Reader(HTMLParser):
    def __init__(self, url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base = url
        self.title = ""
        self.text: list[str] = []
        self.main: list[str] = []
        """The part of `text` inside <main>."""
        self.links: dict[str, str] = {}
        self.main_links: dict[str, str] = {}
        self._main_depth = 0
        self._skipping: list[str] = []
        self._in_title = False
        self._href: str | None = None
        self._link_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in SKIPPED:
            self._skipping.append(tag)
        elif self._skipping:
            return
        elif tag == "title":
            self._in_title = True
        elif tag == "a":
            self._href, self._link_text = dict(attrs).get("href"), []
        if tag == "main":
            self._main_depth += 1
        if tag in BLOCKS:
            self._add("\n")

    def _add(self, data: str) -> None:
        self.text.append(data)
        if self._main_depth:
            self.main.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in self._skipping:
            # Also closes what was left open inside it.
            while self._skipping.pop() != tag:
                pass
            return
        if self._skipping:
            return
        if tag == "title":
            self._in_title = False
        elif tag == "a" and self._href:
            self._add_link(self._href)
            self._href = None
        if tag in BLOCKS:
            self._add("\n")
        if tag == "main" and self._main_depth:
            self._main_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skipping:
            return
        if self._in_title:
            self.title += data
            return
        self._add(data)
        if self._href:
            self._link_text.append(data)

    def _add_link(self, href: str) -> None:
        text = " ".join("".join(self._link_text).split())[:MAX_LINK_TEXT]
        try:
            url = urldefrag(urljoin(self.base, href)).url
        except ValueError:
            return
        if text and url.startswith("https://"):
            links = self.main_links if self._main_depth else self.links
            links.setdefault(url, text)


def read_html(url: str, html: str) -> FetchedPage:
    reader = _Reader(url)
    reader.feed(html)
    reader.close()
    text = _lines(reader.main)
    if len(text) < MIN_MAIN_LENGTH:
        text = _lines(reader.text)
    links = reader.main_links | reader.links  # those of the main content first
    return FetchedPage(
        url=url,
        title=" ".join(reader.title.split()),
        text=text,
        links=tuple(Link(label, link) for link, label in links.items()),
    )


def _lines(parts: list[str]) -> str:
    lines = (" ".join(line.split()) for line in "".join(parts).split("\n"))
    return "\n".join(line for line in lines if line)
