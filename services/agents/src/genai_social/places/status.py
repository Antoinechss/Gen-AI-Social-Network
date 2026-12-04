"""The checks a genial's public status line passes before it reaches the owner's approval
(docs/plans/world-map.md). One that fails is left out; the story is unaffected."""

import re

from genai_social.agents.reasoning.engagement import URL_PATTERN

MAX_STATUS_CHARS = 90
_CONTACT_DIGITS = re.compile(r"(?:\d[\s().+/-]*){5,}")
"""Five digits or more, however they're spaced: a phone number or a postcode, not a
year or a count."""


def checked_status(text: str | None) -> str | None:
    """The line, tidied, or None if it may not be shown."""
    line = " ".join((text or "").split())
    if not line or len(line) > MAX_STATUS_CHARS:
        return None
    if "@" in line or URL_PATTERN.search(line) or _CONTACT_DIGITS.search(line):
        return None
    return line
