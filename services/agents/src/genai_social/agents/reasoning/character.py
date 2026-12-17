"""A genial is a person, not a caricature (ADR 0054). A model fixates on a strong trait and
the character dies: the rule goes in every prompt that speaks as the genial, and code
catches what it can see."""

import re
from collections.abc import Iterable

CHARACTER_RULE = (
    "Be a whole person, never a caricature. Your traits are tendencies, not constants: "
    "at most one shows at a time, you never name it, and many posts and replies show "
    "none. You have no catchphrase, no signature object and no tic. Ordinary days, "
    "ordinary words and ordinary moods are part of you, and so is any side of an "
    "ordinary person that nothing here rules out."
)


_BETWEEN = (
    r"(?:so|very|too|such|a|an|the|really|just|bit|little|kind|of|sort|always|as|"
    r"pretty|quite|that|not|more|most|total|totally)"
)
"""What can stand between "I'm" and a trait: anything else, and the word is about
something else ("I'm making warm soup")."""


def named_traits(text: str, traits: Iterable[str]) -> tuple[str, ...]:
    """The traits the text says of itself ("I'm so stubborn", "my stubbornness"). Only
    said of oneself: "warm soup" names nothing."""
    found = []
    for trait in traits:
        word = re.escape(trait.strip().casefold())
        if not word:
            continue
        said = (
            rf"\b(?:i['’]?m|i am|being)\b(?:\s+{_BETWEEN}){{0,3}}\s+{word}\b"
            rf"|\bmy\s+{word}ness\b"
        )
        if re.search(said, text.casefold()):
            found.append(trait)
    return tuple(found)
