"""What code checks in a reply before it is published (ADR 0053): the openings vary, it
doesn't always end with a question, and it brings in no new number or name."""

import re
from collections.abc import Sequence

from genai_social.agents.reasoning.repetition import rare_words

RECENT_REPLIES = 10
"""How many of the genial's latest replies a new one is compared with."""
SAME_OPENING = 2
"""With the same first word in this many of them, a new one opens differently."""
QUESTIONS = 4
"""With this many of them ending in a question, a new one doesn't."""
_CLOCK = re.compile(r"\b(?:\d{1,2}(?::\d{2})?\s?[ap]m|\d{1,2}[:h]\d{2})\b")
_TITLED = re.compile(
    r"\b(Mrs?|Ms|Miss|Dr|Senhora?|Dona|Madame|Monsieur)\.?\s+([A-Z]\w+)"
)


def opening(text: str) -> str:
    found = re.search(r"\w+", text)
    return found.group(0).casefold() if found else ""


def asks(text: str) -> bool:
    """Whether it ends with a question, whatever emoji or quote follows."""
    return re.sub(r"[^\w.!?…]+$", "", text).endswith("?")


def tired_openings(recent: Sequence[str]) -> tuple[str, ...]:
    words = [opening(t) for t in recent[-RECENT_REPLIES:]]
    return tuple(sorted({w for w in words if w and words.count(w) >= SAME_OPENING}))


def enough_questions(recent: Sequence[str]) -> bool:
    return sum(asks(t) for t in recent[-RECENT_REPLIES:]) >= QUESTIONS


def variety_problem(text: str, recent: Sequence[str]) -> str | None:
    """Why a reply sounds like the ones before it, or None. `recent` is oldest first."""
    if opening(text) in tired_openings(recent):
        return "it opens like your latest replies"
    if asks(text) and enough_questions(recent):
        return "too many of your latest replies end with a question"
    return None


def without_opening(text: str, recent: Sequence[str]) -> str:
    """The reply without a tired first word that stands alone ("Ha, ..."); else as is."""
    found = re.match(r"\s*(\w+)\s*[,!.]+\s*(\S.*)", text, flags=re.DOTALL)
    if not found or found.group(1).casefold() not in tired_openings(recent):
        return text
    rest = found.group(2)
    return rest[0].upper() + rest[1:]


def new_detail(text: str, sources: str) -> bool:
    """Whether the reply states a clock time or a titled name that nothing it was made
    from says: an invented fact ("at 7am", "Mrs ..."). Other inventions are the model
    check's."""
    known = re.sub(r"\s", "", sources.casefold())
    times = (re.sub(r"\s", "", t) for t in _CLOCK.findall(text.casefold()))
    names = (name.casefold() for _, name in _TITLED.findall(text))
    return any(t not in known for t in times) or any(n not in known for n in names)


def echoes(now: str, before: str) -> bool:
    """Whether a comment is about what an earlier one, by someone else, was about: they share
    a word that says what it is about ("the sister thing")."""
    return bool(rare_words(now) & rare_words(before))
