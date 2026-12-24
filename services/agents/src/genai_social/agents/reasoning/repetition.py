"""Words and expressions a genial keeps coming back to (ADR 0054). Code counts them over
the latest posts and replies; the overused ones are kept out of the next. A joke told again
is caught by its words: code can't tell a joke from another sentence."""

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from itertools import pairwise

POSTS_COUNTED = 5
REPLIES_COUNTED = 10
TOO_OFTEN = 3
"""In this many of them, a word or an expression is kept out of the next."""
MOST_BANNED = 10
PHRASE_WORDS = 3
_FUNCTION = frozenset(
    [
        "a",
        "an",
        "the",
        "and",
        "or",
        "but",
        "if",
        "so",
        "as",
        "at",
        "by",
        "for",
        "from",
        "in",
        "into",
        "of",
        "on",
        "onto",
        "off",
        "out",
        "over",
        "under",
        "to",
        "up",
        "down",
        "with",
        "without",
        "about",
        "after",
        "before",
        "again",
        "i",
        "i'm",
        "i've",
        "i'll",
        "me",
        "my",
        "mine",
        "we",
        "us",
        "our",
        "you",
        "your",
        "you're",
        "he",
        "him",
        "his",
        "she",
        "her",
        "they",
        "them",
        "their",
        "it",
        "its",
        "it's",
        "this",
        "that",
        "these",
        "those",
        "there",
        "here",
        "is",
        "am",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "do",
        "does",
        "did",
        "doing",
        "have",
        "has",
        "had",
        "having",
        "will",
        "would",
        "can",
        "could",
        "shall",
        "should",
        "may",
        "might",
        "must",
        "not",
        "no",
        "yes",
        "don't",
        "didn't",
        "can't",
        "won't",
        "what",
        "which",
        "who",
        "whom",
        "how",
        "when",
        "where",
        "why",
        "then",
        "than",
        "too",
        "very",
        "just",
        "also",
        "only",
        "even",
        "still",
        "now",
        "all",
        "any",
        "some",
        "each",
        "every",
        "more",
        "most",
        "other",
        "another",
        "one",
        "two",
    ]
)
"""Words that only hold a sentence together."""
_COMMON = _FUNCTION | frozenset(
    [
        "like",
        "come",
        "came",
        "coming",
        "goes",
        "going",
        "gone",
        "went",
        "get",
        "gets",
        "got",
        "getting",
        "make",
        "makes",
        "made",
        "making",
        "take",
        "takes",
        "took",
        "taken",
        "taking",
        "give",
        "gives",
        "gave",
        "given",
        "see",
        "sees",
        "saw",
        "seen",
        "look",
        "looks",
        "looked",
        "want",
        "wants",
        "wanted",
        "need",
        "needs",
        "know",
        "knows",
        "knew",
        "think",
        "thinks",
        "thought",
        "say",
        "says",
        "said",
        "tell",
        "tells",
        "told",
        "ask",
        "asks",
        "asked",
        "let",
        "lets",
        "put",
        "keep",
        "keeps",
        "kept",
        "find",
        "finds",
        "found",
        "leave",
        "leaves",
        "left",
        "turn",
        "turns",
        "turned",
        "start",
        "starts",
        "started",
        "try",
        "tries",
        "tried",
        "good",
        "great",
        "nice",
        "little",
        "small",
        "big",
        "new",
        "old",
        "first",
        "last",
        "next",
        "back",
        "home",
        "day",
        "days",
        "today",
        "tonight",
        "morning",
        "night",
        "week",
        "time",
        "thing",
        "things",
        "someone",
        "somebody",
        "everyone",
        "everybody",
        "nobody",
        "anyone",
        "nothing",
        "something",
        "anything",
        "everything",
        "people",
        "whole",
        "half",
        "much",
        "many",
        "lot",
        "bit",
        "really",
        "actually",
        "finally",
        "already",
        "almost",
        "always",
        "never",
        "maybe",
        "sure",
        "well",
        "right",
        "way",
        "out",
        "love",
        "loves",
        "happy",
        "because",
        "while",
        "until",
        "once",
        "though",
    ]
)
"""Words too ordinary to be a tic on their own: an expression needs one that isn't
here."""


def _tokens(text: str) -> list[str]:
    found = re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)*", text.casefold())
    return [w.replace("’", "'").removesuffix("'s") for w in found]


def _of(text: str) -> frozenset[str]:
    """The words and expressions of one text, each once."""
    tokens = _tokens(text)
    words = {
        w.removesuffix("s") if len(w) > 4 else w
        for w in tokens
        if len(w) >= 4 and w not in _COMMON
    }
    for start in range(len(tokens) - PHRASE_WORDS + 1):
        run = tokens[start : start + PHRASE_WORDS]
        if any(w not in _COMMON for w in run):
            words.add(" ".join(run))
    return frozenset(words)


def overused(texts: Sequence[str], keep: Iterable[str] = ()) -> tuple[str, ...]:
    """The words and expressions in too many of these texts, the most used first. Nothing
    `keep` says is banned: a name, a home town, what the next one must be about."""
    counts = Counter(item for text in texts for item in _of(text))
    kept = frozenset().union(*(_of(k) for k in keep), *(set(_tokens(k)) for k in keep))
    often = [
        (item, count)
        for item, count in counts.items()
        if count >= TOO_OFTEN and item not in kept
    ]
    # Expressions first at the same count: they say more than one of their words.
    often.sort(key=lambda pair: (-pair[1], " " not in pair[0], pair[0]))
    return tuple(item for item, _ in often[:MOST_BANNED])


def uses(text: str, banned: Iterable[str]) -> tuple[str, ...]:
    """The banned words and expressions this text uses."""
    mine = _of(text)
    return tuple(item for item in banned if item in mine)


_CHAT = frozenset(
    ["thank", "thanks", "glad", "haha", "honestly", "honest", "lol", "omg"]
)
"""Words of any reply, too ordinary in one to make a line of it."""


def word_pairs(text: str) -> frozenset[str]:
    """Its runs of two words that say something together ("smug face", "stays warm"): what
    a reply would say again if it recycled a line (ADR 0080)."""
    tokens = _tokens(text)
    return frozenset(
        f"{a} {b}"
        for a, b in pairwise(tokens)
        if all(len(w) > 2 and w not in _FUNCTION for w in (a, b))
        and any(len(w) >= 4 and w not in _COMMON and w not in _CHAT for w in (a, b))
    )


def rare_words(text: str) -> frozenset[str]:
    """The words of a text that say what it is about: not short, not too ordinary."""
    return frozenset(
        w.removesuffix("s") for w in _tokens(text) if len(w) >= 5 and w not in _COMMON
    )
