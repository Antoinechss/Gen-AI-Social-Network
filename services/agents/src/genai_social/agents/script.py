"""What a genial says out loud in a video (intro and posts): ONE short monologue, written whole
(a hook, the reason, a punchline) and only then split between the speaking shots, and a cheap check
that it is sentences and not fragments, run before any video is paid for.

The check is a heuristic with no language model: it catches what the first real intro had (lines
that were infinitive fragments, with no meaning and no link between them), and may refuse a
sentence that is fine, which only sends the draft back to the model (a cent), never to a paid
video. Plain Python, no I/O."""

import re

SCRIPT_BRIEF = (
    "ONE short spoken monologue, in the first person, in natural everyday English, the way a "
    "creator talks to camera: a hook (what makes people stay), then the reason (what happened, "
    "why), then a punchline. {sentences} sentences, each a complete sentence with a subject and a "
    "verb, each linked to the one before ('so', 'but', 'because', 'and then', 'that's why', or a "
    "'it' or 'that' that points back). Never fragments, never a string of phrases or of "
    "infinitives ('to get lost, to find...'), never a list. At most {words} words in all: it is "
    "said quickly, at about {rate:g} words a second."
)

MIN_SENTENCE_WORDS = 3
MAX_SENTENCE_WORDS = 25
MAX_SENTENCES = 5
MIN_WORDS_FOR_TWO_SENTENCES = 10
"""Below this, one sentence is a script."""

SUBJECT_WORDS = frozenset(
    [
        "i",
        "we",
        "you",
        "he",
        "she",
        "it",
        "they",
        "this",
        "that",
        "there",
        "here",
        "these",
        "those",
        "who",
        "what",
        "everyone",
        "nobody",
        "someone",
        "somebody",
        "everybody",
    ]
)
"""A sentence that starts with one of these has its subject; a verb follows."""
VERB_WORDS = frozenset(
    [
        "am",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "do",
        "does",
        "did",
        "have",
        "has",
        "had",
        "can",
        "could",
        "will",
        "would",
        "shall",
        "should",
        "may",
        "might",
        "must",
        "get",
        "gets",
        "got",
        "went",
        "go",
        "goes",
        "going",
        "take",
        "takes",
        "took",
        "made",
        "make",
        "makes",
        "said",
        "say",
        "says",
        "see",
        "saw",
        "seen",
        "found",
        "find",
        "finds",
        "lost",
        "lose",
        "loses",
        "think",
        "thought",
        "thinks",
        "know",
        "knew",
        "knows",
        "feel",
        "felt",
        "feels",
        "come",
        "came",
        "comes",
        "left",
        "leave",
        "leaves",
        "ran",
        "run",
        "runs",
        "want",
        "wants",
        "wanted",
        "need",
        "needs",
        "needed",
        "love",
        "loved",
        "loves",
        "like",
        "likes",
        "liked",
        "forgot",
        "forget",
        "forgets",
        "missed",
        "miss",
        "misses",
        "fell",
        "fall",
        "falls",
        "turned",
        "turns",
        "try",
        "tried",
        "tries",
        "keep",
        "keeps",
        "kept",
        "look",
        "looks",
        "looked",
        "ask",
        "asked",
        "asks",
        "tell",
        "told",
        "tells",
        "give",
        "gave",
        "gives",
        "seem",
        "seems",
        "seemed",
        "became",
        "become",
        "becomes",
        "means",
        "mean",
        "meant",
        "happen",
        "happens",
        "happened",
        "stay",
        "stays",
        "stayed",
        "sat",
        "sit",
        "sits",
        "stood",
        "stand",
        "stands",
        "walk",
        "walks",
        "walked",
        "wait",
        "waits",
        "waited",
        "ate",
        "eat",
        "eats",
        "drank",
        "drink",
        "drinks",
        "bought",
        "buy",
        "buys",
        "wore",
        "wear",
        "wears",
        "carry",
        "carries",
        "carried",
        "follow",
        "follows",
        "followed",
        "bring",
        "brings",
        "brought",
        "let",
        "lets",
        "put",
        "puts",
        "ended",
        "end",
        "ends",
        "started",
        "start",
        "starts",
        "begin",
        "began",
        "begins",
        "show",
        "shows",
        "showed",
        "knew",
        "learn",
        "learned",
        "learns",
        "promised",
        "promise",
        "promises",
    ]
)
LINKS = frozenset(
    [
        "so",
        "but",
        "because",
        "and",
        "then",
        "now",
        "still",
        "anyway",
        "honestly",
        "plus",
        "also",
        "which",
        "that's",
        "thats",
        "turns",
        "yet",
        "okay",
        "well",
        "first",
        "next",
        "finally",
        "later",
        "suddenly",
        "meanwhile",
        "instead",
        "though",
        "however",
    ]
)
"""A sentence that starts with one of these is linked to the one before it."""
BACK_REFERENCES = frozenset(
    [
        "it",
        "that",
        "this",
        "them",
        "there",
        "those",
        "they",
        "these",
        "he",
        "she",
        "its",
        "their",
    ]
)
"""Words that point back to something said before."""
SUBORDINATORS = frozenset(
    ["because", "which", "whereas", "although", "though", "while"]
)
"""A sentence that is only a clause of one of these has no main clause."""

_SENTENCE = re.compile(r"[^.!?]+[.!?]+(?:[\"')\]]+)?|[^.!?]+$")
_WORD = re.compile(r"[A-Za-z][A-Za-z']*")


def sentences(text: str) -> list[str]:
    """The sentences of a text, each with its end mark, spaces tidied."""
    return [" ".join(s.split()) for s in _SENTENCE.findall(text) if s.strip()]


def _words(sentence: str) -> list[str]:
    return [w.lower().strip("'") for w in _WORD.findall(sentence)]


def _verbish(word: str) -> bool:
    return word in VERB_WORDS or (len(word) > 3 and word.endswith("ed"))


def sentence_problem(sentence: str) -> str | None:
    """Why this is not a sentence a person would say, or None."""
    words = _words(sentence)
    if len(sentence.split()) < MIN_SENTENCE_WORDS:
        return "is too short to be a sentence"
    if len(sentence.split()) > MAX_SENTENCE_WORDS:
        return "is too long to say in one breath"
    if not sentence[0].isupper() and not sentence[0].isdigit():
        return "does not start with a capital letter"
    if not sentence.rstrip("\"')]").endswith((".", "!", "?")):
        return "has no end mark"
    first = words[0] if words else ""
    if first == "to":
        return "starts with an infinitive (a fragment)"
    if first in SUBORDINATORS and not any(_verbish(w) for w in words[1:]):
        return "is a clause without a main sentence"
    # "Getting lost in Lisbon." has no subject; "Walking home, I realised..." has one later.
    if (
        first.endswith("ing")
        and first not in SUBJECT_WORDS
        and not any(w in SUBJECT_WORDS for w in words[1:])
    ):
        return "starts with an -ing word and has no subject (a fragment)"
    has_subject = any(
        w in SUBJECT_WORDS for w in words[:4]
    )  # "So now I just call it brunch."
    # Any other word that looks like a verb form (packs, wanted) lets it pass: a missed
    # fragment costs less than refusing a sentence, since refused drafts are drafted again.
    inflected = any(len(w) > 3 and w.endswith(("s", "ed")) for w in words)
    if not has_subject and not inflected and not any(_verbish(w) for w in words):
        return "has no subject or verb (a fragment)"
    return None


def _linked(sentence: str) -> bool:
    words = _words(sentence)
    return bool(words) and (
        words[0] in LINKS
        or any(w in BACK_REFERENCES or w in LINKS for w in words[1:4])
        or words[0] in BACK_REFERENCES
    )


def script_problems(
    text: str, *, max_words: int | None = None, linked: bool = True
) -> list[str]:
    """What is wrong with a spoken script, in words the model can act on; empty if it is fine.
    `linked=False` leaves out the checks that it is several sentences and that they follow from each other (posts: their
    narration is facts a person can read in any order; the intro's monologue is a story)."""
    found = sentences(text)
    problems: list[str] = []
    total = len(text.split())
    if not found:
        return ["the script is empty"]
    if max_words is not None and total > max_words:
        problems.append(f"{total} words, at most {max_words}")
    if len(found) > MAX_SENTENCES:
        problems.append(f"{len(found)} sentences, at most {MAX_SENTENCES}")
    if linked and len(found) < 2 and total >= MIN_WORDS_FOR_TWO_SENTENCES:
        problems.append("one long sentence: write a hook, a reason and a punchline")
    for number, sentence in enumerate(found, start=1):
        if (why := sentence_problem(sentence)) is not None:
            problems.append(f"sentence {number} ({sentence!r}) {why}")
    if linked and len(found) >= 2:
        links = sum(1 for s in found[1:] if _linked(s))
        needed = (len(found) - 1 + 1) // 2
        if links < needed:
            problems.append(
                "the sentences are not linked: each should follow from the one before "
                "('so', 'but', 'because', 'that's why', or an 'it'/'that' pointing back)"
            )
    return problems


def spread(script: str, lengths: list[float]) -> list[str]:
    """The script's sentences, in order, between shots of these lengths (the shots that speak):
    each shot gets whole sentences, in proportion to its length, and none gets nothing while
    another has two, when there are enough sentences. Fewer sentences than shots: the first
    shots get one each and the last ones nothing."""
    parts = sentences(script)
    if not lengths:
        return []
    if len(parts) <= len(lengths):
        return [*parts, *([""] * (len(lengths) - len(parts)))]
    total = sum(lengths)
    words = [len(p.split()) for p in parts]
    out: list[list[str]] = [[] for _ in lengths]
    shot, spent, elapsed = 0, 0, lengths[0]
    all_words = sum(words)
    for index, (part, count) in enumerate(zip(parts, words, strict=True)):
        left = len(parts) - index  # sentences still to place
        shots_left = len(lengths) - shot
        # Move on when this shot has its share, but keep one sentence for every shot after it.
        share = all_words * elapsed / total
        if (
            out[shot]
            and shot < len(lengths) - 1
            and (spent >= share or left <= shots_left - 1)
        ):
            shot += 1
            elapsed += lengths[shot]
        out[shot].append(part)
        spent += count
    return [" ".join(p) for p in out]
