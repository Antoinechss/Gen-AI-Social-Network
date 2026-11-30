"""The part of the fact check that needs no model: numbers, units and qualifiers.

Each number in a post must be in one quote, with the same unit and qualifiers. Each
qualifier without a number must be in a quote. This only knows the words listed here
and in quantities.py, can't tell what a number is about, and reads each sentence on its own ("Solar day?
243 days." is two checks): the model checks the rest.
When unsure, it rejects: a rewrite costs less than a wrong fact.
"""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field

from genai_social.agents.reasoning.quantities import Quantity, quantities
from genai_social.agents.schemas.drafting import PostDraft, SourcedNotes

# --- Qualifiers ---

KINDS = {
    "solar": ("day type", r"solar(?! system)"),
    "sidereal": ("day type", r"sidereal"),
    "synodic": ("day type", r"synodic"),
    "average": (
        "statistic",
        r"averag(?:e|es|ed|ing)|mean(?= (?!that|the|it|you|we|to|by|for)\w)",
    ),
    "median": ("statistic", r"median"),
    "maximum": ("statistic", r"maximum|max|peak"),
    "minimum": ("statistic", r"minimum"),
    "radius": ("size", r"radius"),
    "diameter": ("size", r"diameter"),
    "circumference": ("size", r"circumference"),
}
"""Name -> (group, words). A number has at most one of each group: they contradict
each other, and leaving one out changes what the number means."""
LIMITS = {
    "about": r"about|around|approximately|approx|roughly|circa|~|≈",
    "almost": r"almost|nearly|just under",
    "at least": r"at least|no less than|no fewer than|a minimum of",
    "up to": r"up to|at most|as much as|as many as|no more than|a maximum of",
    "more than": r"(?<!no )(?:more|greater|longer|larger|higher|bigger|older|farther"
    r"|hotter|heavier|faster|deeper) than|over|above|exceed(?:s|ing)?",
    "less than": r"(?<!no )(?:less|fewer|shorter|smaller|lower|closer|younger|colder"
    r"|lighter|slower) than|under|below",
}
"""Only count right before a number."""
CLAIMS = {
    "first": r"(?<!at )first(?!,)|1st",
    "only": r"(?<!not )only|sole",
    "never": r"never",
    "always": r"always",
    "largest": r"largest|biggest",
    "smallest": r"smallest",
    "hottest": r"hottest|warmest",
    "coldest": r"coldest",
    "fastest": r"fastest",
    "slowest": r"slowest",
    "oldest": r"oldest",
    "youngest": r"youngest",
    "closest": r"closest|nearest",
    "farthest": r"farthest|furthest",
    "highest": r"highest|tallest",
    "lowest": r"lowest",
    "deepest": r"deepest",
    "longest": r"longest",
    "shortest": r"shortest",
    "brightest": r"brightest",
    "heaviest": r"heaviest|most massive",
}
"""Must be in the quote, but the post can leave them out."""


def _words(pattern: str) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w)(?:{pattern})(?!\w)", re.IGNORECASE)


_KINDS = {name: (group, _words(words)) for name, (group, words) in KINDS.items()}
_LIMITS = {
    name: re.compile(rf"(?<!\w)(?:{words}) ?(?:the |an? )?$", re.IGNORECASE)
    for name, words in LIMITS.items()
}
_CLAIMS = {name: _words(words) for name, words in CLAIMS.items()}


# --- Reading a text ---

_IGNORED = re.compile(
    # Links, hashtags and mentions; the model sees them.
    r"(?:https?://|www\.)[^\s)]*[^\s).,!?]"
    r"|\b(?:[a-z0-9-]+\.)+(?:com|org|net|gov|edu|int|eu|uk|io)\b(?:/[^\s),]*[^\s),.!?])?"
    r"|(?<!\w)#(?=\w*[^\W\d])\w+|(?<!\w)@\w+"
)
_SHORT = re.compile(r"\b(approx|max|avg|vs)\.", re.IGNORECASE)
_SENTENCE = re.compile(r"(?<=[.!?])[\"')\]]*\s+|\n+")
_LIST_NUMBER = re.compile(r"^\s*\d{1,2}[.)]\s+(?=\S)", re.MULTILINE)
_BRACKETS = re.compile(r" ?\([^()]*\)")
"""Right after a number, they're about it: "243 days (sidereal)"."""
_CLAUSE = re.compile(r", (?!\d{4})|[;:()]| but | while | whereas ", re.IGNORECASE)


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKC", _IGNORED.sub(" ", text))
    text = _LIST_NUMBER.sub("", text)
    text = re.sub(r"(?<=\d)\s*–\s*(?=\d)", "-", text)
    text = re.sub("[–—]", " ; ", text).translate(
        {ord("−"): "-", ord("‐"): "-", ord("‑"): "-"}
    )
    return _SHORT.sub(r"\1", text)


@dataclass(frozen=True)
class Fact:
    """A number with its qualifiers, or only qualifiers."""

    sentence: str
    quantity: Quantity | None = None
    kinds: dict[str, str] = field(default_factory=dict)
    """Group -> name."""
    limit: str | None = None
    claims: frozenset[str] = frozenset()


def _clause(sentence: str, quantity: Quantity) -> tuple[int, int]:
    start, end = 0, len(sentence)
    for boundary in _CLAUSE.finditer(sentence):
        if boundary.end() <= quantity.start:
            start = boundary.end()
        elif boundary.start() >= quantity.end:
            return start, boundary.start()
    return start, end


def _facts(sentence: str) -> list[Fact]:
    found = quantities(sentence)
    kinds = sorted(
        (match.start(), group, name)
        for name, (group, words) in _KINDS.items()
        for match in words.finditer(sentence)
    )
    claims = [
        (match.start(), name)
        for name, words in _CLAIMS.items()
        for match in words.finditer(sentence)
        # "only 225 days" isn't "the only one".
        if not (name == "only" and any(q.start == match.end() + 1 for q in found))
    ]
    facts, used, taken = [], set[int](), set[int]()
    previous_end = 0
    for number, quantity in enumerate(found):
        start, end = _clause(sentence, quantity)
        brackets = _BRACKETS.match(sentence, quantity.end)
        if brackets:
            end = brackets.end()
        last = number + 1 == len(found) or found[number + 1].start >= end
        own: dict[str, tuple[int, str]] = {}
        for at, group, name in kinds:
            # The closest one before the number wins: back to the previous number, or
            # further in the same clause. Otherwise, the first one after it, which is
            # then only about this number.
            if at not in taken and (
                min(start, previous_end) <= at < quantity.start
                or (last and group not in own and quantity.end <= at < end)
            ):
                own[group] = (at, name)
        near = {(at, name) for at, name in claims if start <= at < end}
        used |= {at for at, _ in own.values()} | {at for at, _ in near}
        taken |= {at for at, _ in own.values() if at >= quantity.end}
        before = sentence[: quantity.start]
        facts.append(
            Fact(
                sentence=sentence,
                quantity=quantity,
                kinds={group: name for group, (_, name) in own.items()},
                limit=next((n for n, w in _LIMITS.items() if w.search(before)), None),
                claims=frozenset(name for _, name in near),
            )
        )
        previous_end = quantity.end
    left = {name for at, _, name in kinds if at not in used}
    left |= {name for at, name in claims if at not in used}
    return [*facts, *(Fact(sentence, claims=frozenset({n})) for n in sorted(left))]


def facts(text: str) -> list[Fact]:
    sentences = (part.strip() for part in _SENTENCE.split(_plain(text)))
    return [fact for sentence in sentences if sentence for fact in _facts(sentence)]


# --- Checking a post ---


@dataclass(frozen=True)
class _Quote:
    number: int
    facts: list[Fact]

    def says(self, name: str) -> bool:
        return any(
            name in fact.claims or name in fact.kinds.values() for fact in self.facts
        )


def _differences(fact: Fact, quoted: Fact, quote: _Quote) -> list[str]:
    """How a quote's qualifiers differ from the post's, for the same number."""
    problems = []
    where = f"quote {quote.number}"
    for group in sorted(fact.kinds.keys() | quoted.kinds.keys()):
        mine, theirs = fact.kinds.get(group), quoted.kinds.get(group)
        if mine == theirs:
            continue
        if mine and theirs:
            problems.append(f"the post says {mine!r}, but {where} says {theirs!r}")
        elif mine:
            problems.append(f"{where} doesn't say {mine!r} about this number")
        else:
            problems.append(f"the post leaves out {theirs!r}, which {where} says")
    # Adding "about" only makes a claim weaker.
    if fact.limit != quoted.limit and not (fact.limit == "about" and not quoted.limit):
        if fact.limit and quoted.limit:
            problems.append(
                f"the post says {fact.limit!r}, but {where} says {quoted.limit!r}"
            )
        elif fact.limit:
            problems.append(f"{where} doesn't say {fact.limit!r} about this number")
        else:
            problems.append(f"the post leaves out {quoted.limit!r}, which {where} says")
    problems += [
        f"{where} doesn't say {name!r}"
        for name in sorted(fact.claims)
        if not quote.says(name)
    ]
    return problems


def _conflicts(fact: Fact, quotes: Sequence[_Quote]) -> list[str]:
    """Quotes giving the same amount, in any unit, with a contradicting qualifier."""
    conflicts = []
    for quote in quotes:
        for quoted in quote.facts:
            if not (fact.quantity and quoted.quantity):
                continue
            if not fact.quantity.converts_to(quoted.quantity):
                continue
            for group, mine in fact.kinds.items():
                theirs = quoted.kinds.get(group)
                if theirs and theirs != mine:
                    conflicts.append(
                        f"quote {quote.number} gives that amount "
                        f"({quoted.quantity.text} {quoted.quantity.unit}) as "
                        f"{theirs!r}, not {mine!r}"
                    )
    return conflicts


def _number_problem(fact: Fact, number: Quantity, quotes: Sequence[_Quote]) -> str:
    """Why no quote supports a number; empty if one does."""
    attempts: list[list[str]] = []
    units: list[str] = []
    for quote in quotes:
        for quoted in quote.facts:
            if quoted.quantity is None:
                continue
            if number.same_as(quoted.quantity):
                attempts.append(_differences(fact, quoted, quote))
            elif number.value == quoted.quantity.value:
                unit = quoted.quantity.unit or "no unit"
                units.append(f"quote {quote.number} has it with {unit}")
    if [] in attempts:
        return ""
    if attempts:
        problems = min(attempts, key=len)
    else:
        unit = f"with the unit {number.unit!r}" if number.unit else "without a unit"
        problems = [f"no quote has this number {unit}", *units[:1]]
    return "; ".join([*problems, *_conflicts(fact, quotes)])


def check_claims(draft: PostDraft, sources: SourcedNotes) -> tuple[str, ...]:
    """One precise problem per number or qualifier the quotes don't support."""
    quotes = [
        _Quote(number, facts(source.quote))
        for number, source in enumerate(sources.quotes, start=1)
    ]
    problems = []
    for text in (draft.caption, draft.narration or ""):
        for fact in facts(text):
            if fact.quantity:
                problem = _number_problem(fact, fact.quantity, quotes)
                what = repr(fact.quantity.text)
            else:
                [name] = fact.claims
                found = any(quote.says(name) for quote in quotes)
                problem = "" if found else f"no quote says {name!r}"
                what = repr(name)
            if problem:
                problems.append(f"{what} in {fact.sentence!r}: {problem}")
    return tuple(dict.fromkeys(problems))
