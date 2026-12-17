"""No accessory and no side character in every post (ADR 0053). Code counts what each
published post showed and leaves out what was in too many of the last ones."""

import re
from collections.abc import Iterable, Sequence

WINDOW = 5
"""How many published posts are counted."""
MOST = 3
"""In this many of them, an item is left out of the next post."""
MAX_FEATURES = 8
"""Per post: the rest of a long list is not kept."""
_DETERMINER = r"(?:(?:an?|the|her|his|their)\s+)?"
_ADJECTIVES = r"(?:[\w'-]+\s+){0,3}?"


def _words(item: str) -> list[str]:
    return [w.removesuffix("s") for w in re.findall(r"\w+", item.casefold())]


def same(a: str, b: str) -> bool:
    """Two short names for one thing or one person: "ladle" and "dented big ladle"."""
    first, second = set(_words(a)), set(_words(b))
    if not first or not second:
        return False
    return len(first & second) / min(len(first), len(second)) >= 0.6


def mentions(text: str, item: str) -> bool:
    """Whether the text names the item, by the last word of its name."""
    words = _words(item)
    return bool(words) and words[-1] in _words(text)


def shown_in(
    features: Sequence[str], signature: Iterable[str], texts: Iterable[str]
) -> tuple[str, ...]:
    """What a post showed: what its plan listed, and the signature items its words
    name."""
    every = " ".join(texts)
    found = [s for s in signature if mentions(every, s)]
    for feature in features[:MAX_FEATURES]:
        if feature.strip() and not any(same(feature, f) for f in found):
            found.append(feature.strip())
    return tuple(found)


def overused(recent: Sequence[Sequence[str]], keep: str = "") -> tuple[str, ...]:
    """What was in too many of the last posts, newest last. `keep` is what the next post
    must be about: nothing it names is left out."""
    window = recent[-WINDOW:]
    names: list[str] = []
    for post in window:
        names += [n for n in post if not any(same(n, seen) for seen in names)]
    return tuple(
        name
        for name in names
        if sum(any(same(name, n) for n in post) for post in window) >= MOST
        and not mentions(keep, name)
    )


def look_without(description: str, items: Iterable[str]) -> str:
    """The character's look without the items left out of this post. Only a phrase that
    can be cut cleanly is cut: the look itself never breaks."""
    for item in items:
        words = _words(item)
        if not words:
            continue
        phrase = rf"{_DETERMINER}{_ADJECTIVES}{re.escape(words[-1])}s?\b"
        for pattern in (
            # "a yellow apron over a striped top"
            rf"\b(?:an?|her|his|their)\s+{_ADJECTIVES}{re.escape(words[-1])}s?\s+over\s+",
            # "with round glasses and a grey beard"
            rf"(?<=\bwith ){phrase}\s+and\s+",
            # "a grey beard and round glasses", "curly hair, round glasses."
            rf"(?:,\s*|\s+(?:and|with|wearing)\s+){phrase}(?=\s*(?:[,.;]|$|\band\b))",
        ):
            description = re.sub(pattern, "", description, flags=re.IGNORECASE)
    return description
