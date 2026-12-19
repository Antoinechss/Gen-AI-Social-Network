"""What a genial says out loud in a video (intro and posts): ONE short monologue, written whole
(a hook, the reason, a punchline) and only then split between the speaking shots, and a cheap check
that it is sentences and not fragments, run before any video is paid for.

The check is a heuristic with no language model: it catches what the first real intro had (lines
that were infinitive fragments, with no meaning and no link between them), and may refuse a
sentence that is fine, which only sends the draft back to the model (a cent), never to a paid
video. Plain Python, no I/O."""

import re
from typing import NamedTuple

AIM_BELOW = 4
"""The prompt says the limit as a hard number and asks for this many words fewer: a model
that is aiming at the limit lands over it."""

SCRIPT_BRIEF = (
    "ONE short spoken monologue, in the first person, in natural everyday English, the way a "
    "creator talks to camera: a hook (what makes people stay), then the reason (what happened, "
    "why), then a punchline. {sentences} sentences, each a complete sentence with a subject and a "
    "verb, each linked to the one before ('so', 'but', 'because', 'and then', 'that's why', or a "
    "'it' or 'that' that points back). Never fragments, never a string of phrases or of "
    "infinitives ('to get lost, to find...'), never a list. HARD LIMIT: at most {words} words "
    "in all, counting every word: aim for {aim}. It is said quickly, at about {rate:g} words a "
    "second."
)

FRAGMENT = "has no subject or verb (a fragment)"
MIN_SENTENCE_WORDS = 2
SHORT_SENTENCE_WORDS = 5
"""Only a sentence this short is refused for having no verb: a longer one that the word list
doesn't know ('A pigeon stole my sandwich.') is far more often a sentence than a fragment."""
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
        "i'm",
        "i've",
        "i'll",
        "i'd",
        "we're",
        "we've",
        "you're",
        "you've",
        "they're",
        "he's",
        "she's",
        "it's",
        "there's",
        "that's",
        "here's",
        "who's",
        "what's",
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
_INNER_DOT = re.compile(
    r"\b(?:Mrs|Mr|Ms|Dr|St|Prof|vs)\.(?=\s)|(?<=\d)\.(?=\d)|(?<=\b[A-Za-z])\.(?=[A-Za-z]\b)"
)
"""A dot that ends no sentence: a title ("Mrs. Alvarez"), a number ("7.30") or the inside of
an abbreviation ("6 a.m.")."""
_HELD = "\u2024"
_ABBREVIATION_END = re.compile(rf"\b[A-Za-z]{_HELD}[A-Za-z]\.$")
_OPENING_WORDS = 3
"""'At 6 a.m. Odile knocked.': an abbreviation this early ends no sentence."""


def sentences(text: str) -> list[str]:
    """The sentences of a text, each with its end mark, spaces tidied."""
    held = _INNER_DOT.sub(lambda m: m.group().replace(".", _HELD), text)
    found: list[str] = []
    for part in _SENTENCE.findall(held):
        sentence = " ".join(part.split())
        if not sentence:
            continue
        before = found[-1] if found else ""
        if _ABBREVIATION_END.search(before) and (
            sentence[0].islower() or len(before.split()) <= _OPENING_WORDS
        ):
            found[-1] = f"{before} {sentence}"
        else:
            found.append(sentence)
    return [s.replace(_HELD, ".") for s in found]


def _words(sentence: str) -> list[str]:
    return [w.lower().strip("'") for w in _WORD.findall(sentence)]


def _verbish(word: str) -> bool:
    return word in VERB_WORDS or (len(word) > 3 and word.endswith("ed"))


def sentence_problem(sentence: str, *, punchline: bool = False) -> str | None:
    """Why this is not a sentence a person would say, or None. A punchline (the last sentence
    of a story) may be a few words with no verb, like 'Respect, honestly.'"""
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
    if (
        not punchline
        and len(words) <= SHORT_SENTENCE_WORDS
        and not has_subject
        and not inflected
        and not any(_verbish(w) for w in words)
    ):
        return FRAGMENT
    return None


def _linked(sentence: str) -> bool:
    words = _words(sentence)
    return bool(words) and (
        words[0] in LINKS
        or any(w in BACK_REFERENCES or w in LINKS for w in words[1:4])
        or words[0] in BACK_REFERENCES
    )


MAX_FRAGMENTS = 1
"""A spoken script may have one verbless scrap ("Elias here." "Big city.") but not a chain of
them: the first real intro was infinitive fragments with no link between them."""


SCRAP_WORDS = 3


def _scrap(sentence: str) -> bool:
    """Three words or fewer with no subject and no verb, 'No friends. Big office.'. A plural
    noun ends in 's' too, so only a listed verb or an -ed form counts here; a longer sentence
    ('Pigeons gather on the roof.') is a sentence far more often than a scrap."""
    words = _words(sentence)
    return (
        len(words) <= SCRAP_WORDS
        and not any(w in SUBJECT_WORDS for w in words[:4])
        and not any(w in VERB_WORDS or (len(w) > 3 and w.endswith("ed")) for w in words)
    )


def first_name(display_name: str) -> str:
    """The name a person says first: 'Elias Ward' -> 'Elias'."""
    parts = display_name.split()
    return parts[0].strip(".,!?'\"") if parts else ""


class Check(NamedTuple):
    """One rule applied to a script, passed or not (what a person reads to see why)."""

    name: str
    ok: bool
    detail: str
    blocking: bool = True
    """A failed check that is not blocking is a warning: the script is used anyway."""


def script_checks(
    text: str,
    *,
    max_words: int | None = None,
    linked: bool = True,
    name: str | None = None,
) -> list[Check]:
    """Every rule applied to a spoken script, with its verdict. `linked=False` leaves out the
    checks that it is several sentences and that they follow from each other (posts: their
    narration is facts a person can read in any order; the intro's monologue is a story). The
    link between sentences is only ever a warning: a word list can't see a link, and the
    fragments that matter are caught by the other rules."""
    found = sentences(text)
    total = len(text.split())
    if not found:
        return [Check("script", False, "the script is empty")]
    checks: list[Check] = []
    if max_words is not None:
        checks.append(
            Check(
                "words",
                total <= max_words,
                f"{total} words, at most {max_words}"
                if total > max_words
                else f"{total} words (at most {max_words})",
            )
        )
    if name:
        said = re.search(rf"\b{re.escape(name)}\b", text, re.IGNORECASE) is not None
        checks.append(
            Check(
                "first name",
                said,
                f"the character says their first name, {name}"
                if said
                else f"the script must say the character's first name, {name}",
            )
        )
    checks.append(
        Check(
            "sentence count",
            len(found) <= MAX_SENTENCES,
            f"{len(found)} sentences"
            + (f", at most {MAX_SENTENCES}" if len(found) > MAX_SENTENCES else ""),
        )
    )
    if linked:
        one = len(found) < 2 and total >= MIN_WORDS_FOR_TWO_SENTENCES
        checks.append(
            Check(
                "several sentences",
                not one,
                "one long sentence: write a hook, a reason and a punchline"
                if one
                else f"{len(found)} sentences",
            )
        )
    for number, sentence in enumerate(found, start=1):
        why = sentence_problem(
            sentence, punchline=linked and number == len(found) and number > 1
        )
        checks.append(
            Check(
                f"sentence {number}",
                why is None,
                f"sentence {number} ({sentence!r}) {why}" if why else "a sentence",
                # In a post's narration, a short reaction after the first sentence ("Honestly,
                # fair enough.") is how people talk: a warning, not a refusal.
                blocking=linked or number == 1 or why != FRAGMENT,
            )
        )
    scraps = sum(1 for sentence in found if _scrap(sentence))
    if linked and scraps > MAX_FRAGMENTS:
        checks.append(
            Check(
                "fragments",
                False,
                f"{scraps} sentences are scraps with no subject or verb: a chain of "
                "fragments, not something a person says",
            )
        )
    if linked and len(found) >= 2:
        links = sum(1 for s in found[1:] if _linked(s))
        needed = (len(found) - 1 + 1) // 2
        checks.append(
            Check(
                "linked",
                links >= needed,
                f"{links} of {len(found) - 1} sentences point back to the one before"
                if links >= needed
                else "the sentences are not linked: each should follow from the one "
                "before ('so', 'but', 'because', 'that's why', or an 'it'/'that' pointing "
                "back)",
                blocking=False,
            )
        )
    return checks


def script_problems(
    text: str,
    *,
    max_words: int | None = None,
    linked: bool = True,
    name: str | None = None,
) -> list[str]:
    """What is wrong with a spoken script, in words the model can act on; empty if it is fine.
    Only the blocking checks count (`script_checks` has them all)."""
    return [
        c.detail
        for c in script_checks(text, max_words=max_words, linked=linked, name=name)
        if not c.ok and c.blocking
    ]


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
