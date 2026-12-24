"""What code checks in a reply before it is published (ADR 0053): the openings vary, it
doesn't always end with a question, and it brings in no new number or name."""

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from typing import Any

from genai_social.agents.reasoning.repetition import rare_words, word_pairs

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


REPEATED_LINE = 2
"""A phrase already in this many of the latest replies is a line on a loop."""
LINE_WORDS = 4


def _phrases(text: str) -> set[tuple[str, ...]]:
    """Its runs of LINE_WORDS words with at least two real words in them."""
    words = re.findall(r"[\w']+", text.casefold())
    runs = zip(*(words[i:] for i in range(LINE_WORDS)), strict=False)
    return {run for run in runs if sum(len(w) >= 4 for w in run) >= 2}


def looped_line(text: str, recent: Sequence[str]) -> str | None:
    """A phrase of the reply that the latest replies already said again and again."""
    counts = Counter(p for r in recent[-RECENT_REPLIES:] for p in _phrases(r))
    looped = [p for p in _phrases(text) if counts[p] >= REPEATED_LINE]
    return " ".join(looped[0]) if looped else None


JOKE_DAYS = 3
"""A line of a reply, a running joke too, comes back at most once in this many days
(ADR 0080)."""
LINES_SHOWN = 8


_NAME_WORD = re.compile(r"[a-zà-ÿ]+")
NAME_LETTERS = 3


def people_names(
    comments: Iterable[Any], regulars: Iterable[Any] = ()
) -> frozenset[str]:
    """The words of the names of the people a reply answers or knows, casefolded: a reply
    that names them says no line again (ADR 0081)."""
    names = [c.author_handle for c in comments] + [r.username for r in regulars]
    return frozenset(
        w
        for name in names
        for w in _NAME_WORD.findall(name.casefold())
        if len(w) >= NAME_LETTERS
    )


def _lines(text: str, allowed: str, names: frozenset[str]) -> frozenset[str]:
    """The lines of a text, without those the allowed text says or that name someone."""
    return frozenset(
        pair
        for pair in word_pairs(text) - word_pairs(allowed)
        if not names.intersection(pair.split())
    )


def came_back(
    text: str,
    lately: Sequence[str],
    allowed: str = "",
    names: frozenset[str] = frozenset(),
) -> str | None:
    """A line of the reply that a reply of the last JOKE_DAYS days already said, and that
    neither the post nor the comment it answers says; or None (ADR 0080). A person's name,
    and what the two said before, are never such a line (ADR 0081)."""
    said = frozenset().union(*(word_pairs(r) for r in lately))
    found = sorted(_lines(text, allowed, names) & said)
    return found[0] if found else None


def lines_lately(
    lately: Sequence[str], allowed: str = "", names: frozenset[str] = frozenset()
) -> list[str]:
    """The lines the replies of the last JOKE_DAYS days said more than once, the most said
    first: those a new reply is told not to say (ADR 0080), never a person's name."""
    counts = Counter(p for r in lately for p in _lines(r, allowed, names))
    often = [(p, n) for p, n in counts.items() if n >= REPEATED_LINE]
    return [p for p, _ in sorted(often, key=lambda pair: (-pair[1], pair[0]))][
        :LINES_SHOWN
    ]


def variety_problem(text: str, recent: Sequence[str]) -> str | None:
    """Why a reply sounds like the ones before it, or None. `recent` is oldest first."""
    if line := looped_line(text, recent):
        return f"your latest replies keep saying {line!r}: say something else"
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


def knows_them(reply: str, before: Sequence[str], now: str) -> bool:
    """Whether a reply comes back to something said before, that the comment it answers
    doesn't say itself (ADR 0068)."""
    old = frozenset().union(*(rare_words(text) for text in before)) - rare_words(now)
    return not old or bool(rare_words(reply) & old)


RUNNING = 2
"""Comments of one person with the same rare word that make it a running joke."""


def running_words(comments: Sequence[str], lived: str) -> list[str]:
    """What someone keeps coming back to, the most often first. Only what the genial's own
    posts say: a claim repeated is no joke between them (ADR 0050, 0069)."""
    own = rare_words(lived)
    counts = Counter(w for text in comments for w in rare_words(text) & own)
    often = [(w, n) for w, n in counts.items() if n >= RUNNING]
    return [w for w, _ in sorted(often, key=lambda pair: (-pair[1], pair[0]))[:3]]


def wrong_name(reply: str, author: str, others: Sequence[str], said: str) -> str | None:
    """The first name of another commenter a reply uses, unless the comment names them."""
    mine, known = _handle_words(author), _handle_words(said)
    spoken = _handle_words(reply)
    for handle in others:
        first = next(iter(_HANDLE_WORD.findall(handle.casefold())), "")
        if len(first) > 2 and first in spoken and first not in mine | known:
            return first
    return None


_HANDLE_WORD = re.compile(r"[a-zà-ÿ]+")


def _handle_words(text: str) -> frozenset[str]:
    return frozenset(_HANDLE_WORD.findall(text.casefold()))


def echoes(now: str, before: str) -> bool:
    """Whether a comment is about what an earlier one, by someone else, was about: they share
    a word that says what it is about ("the sister thing")."""
    return bool(rare_words(now) & rare_words(before))
