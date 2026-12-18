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


_STEM = 5
"""Letters of a trait word that count as the word: "stubborn", "stubbornly", "stubbornness"."""
_LABELLED = (
    r"{w}\w*\s*[?!.…]*\s*(?:maybe|yes|guilty|true|perhaps|me)\b",
    r"\b(?:call me|called me|name is|makes me|call it)\s+(?:an?\s+|the\s+)?{w}\w*",
    r"\b{w}\w*\s+(?:side|streak|self|nature|me|old me)\b",
)
"""A trait used as a label, said of oneself in other words ("Grumpy? Maybe.")."""
_CLAUSE_WORDS = re.compile(r"[a-z]{4,}")
_LOOSE = frozenset(
    [
        "about",
        "being",
        "never",
        "always",
        "really",
        "still",
        "would",
        "could",
        "should",
        "there",
        "their",
        "these",
        "those",
        "which",
        "where",
        "while",
        "other",
        "another",
        "because",
        "before",
        "after",
        "again",
        "every",
        "this",
        "that",
        "with",
        "from",
        "have",
        "been",
        "will",
        "your",
        "they",
        "them",
        "what",
        "when",
        "were",
        "into",
        "more",
        "most",
        "much",
        "very",
        "just",
        "only",
        "even",
        "some",
        "such",
        "than",
        "then",
    ]
)


def _sentences(text: str) -> list[str]:
    return [p for p in re.split(r"(?<=[.!?…])\s+|\n+", text.casefold()) if p.strip()]


def _says_clause(trait: str, text: str) -> bool:
    """A trait written as a whole clause ("Admitting help is hard for me"): named when one
    sentence has all its telling words."""
    words = [
        w[:_STEM] for w in _CLAUSE_WORDS.findall(trait.casefold()) if w not in _LOOSE
    ]
    if len(words) < 2:
        return False
    return any(all(w in sentence for w in words) for sentence in _sentences(text))


def named_traits(text: str, traits: Iterable[str]) -> tuple[str, ...]:
    """The traits the text says of itself ("I'm so stubborn", "my stubbornness", "Grumpy?
    Maybe."). Only said of oneself: "warm soup" names nothing. A trait written as a clause is
    found by its telling words (ADR 0056)."""
    lowered = text.casefold()
    found = []
    for trait in traits:
        clean = trait.strip().casefold().rstrip(".?! ")
        if not clean:
            continue
        if len(clean.split()) > 2:
            if _says_clause(clean, text):
                found.append(trait)
            continue
        word = re.escape(clean)
        said = (
            rf"\b(?:i['’]?m|i am|being)\b(?:\s+{_BETWEEN}){{0,3}}\s+{word}\b"
            rf"|\bmy\s+{word}ness\b"
        )
        label = "|".join(
            pattern.format(w=re.escape(clean[:_STEM])) for pattern in _LABELLED
        )
        if re.search(said, lowered) or re.search(label, lowered):
            found.append(trait)
    return tuple(found)


def caption_problems(text: str, name: str, handle: str) -> list[str]:
    """Why a caption isn't the genial speaking (ADR 0056): it isn't in the first person, it
    says the genial's own name as if of someone else, or it says a sentence twice."""
    problems = []
    if not _FIRST_PERSON.search(text):
        problems.append("write it in the first person: it is you speaking")
    own = [w for w in (name.split()[0] if name.split() else "", handle) if len(w) >= 3]
    said = _INTRO.sub("", text)
    if any(re.search(rf"\b{re.escape(w)}\b", said, re.IGNORECASE) for w in own):
        problems.append("it speaks of you by name, as if of someone else: say I")
    seen: set[str] = set()
    for sentence in _sentences(text):
        key = " ".join(re.findall(r"[a-z']+", sentence))
        if len(key.split()) >= 3 and key in seen:
            problems.append(f"it says {sentence.strip()!r} twice")
            break
        seen.add(key)
    return problems


_FIRST_PERSON = re.compile(
    r"\b(?:i|i['’](?:m|ve|ll|d)|me|my|mine|myself|we|we['’](?:re|ve|ll)|our|ours|us)\b",
    re.IGNORECASE,
)
_INTRO = re.compile(
    r"\b(?:i['’]?m|i am|it['’]?s|this is|call me|hi,? (?:i['’]?m|i am)|hello,? i['’]?m)\s+\w+",
    re.IGNORECASE,
)
