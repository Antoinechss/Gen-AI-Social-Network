"""Reads the numbers and units of a text, for the fact check.

Only rules, no model: the same text always gives the same result.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal

# --- Units ---

_WORDS = {
    "second": r"seconds?|secs?",
    "minute": r"minutes?|mins?",
    "hour": r"hours?|hrs?",
    "day": r"(?:earth[ -])?days?",
    "week": r"weeks?",
    "month": r"months?",
    "year": r"(?:earth[ -])?years?|yrs?",
    "light-year": r"light[ -]years?",
    "millimetre": r"millimet(?:er|re)s?",
    "centimetre": r"centimet(?:er|re)s?",
    "metre": r"met(?:er|re)s?",
    "kilometre": r"kilomet(?:er|re)s?",
    "inch": r"inch(?:es)?",
    "foot": r"feet|foot",
    "mile": r"miles?",
    "astronomical unit": r"astronomical units?",
    "milligram": r"milligrams?",
    "gram": r"grams?",
    "kilogram": r"kilograms?|kilos?",
    "tonne": r"tonnes?|metric tons?",
    "ton": r"tons?",
    "pound": r"pounds?|lbs?",
    "ounce": r"ounces?",
    "litre": r"lit(?:er|re)s?",
    "calorie": r"calories?",
    "celsius": r"(?:degrees? |° ?)?celsius|(?:degrees? |° ?)c",
    "fahrenheit": r"(?:degrees? |° ?)?fahrenheit|(?:degrees? |° ?)f",
    "kelvin": r"kelvins?",
    "degree": r"degrees?|°",
    "percent": r"percent|per cent|%",
    "mile/hour": r"mph",
    "kilometre/hour": r"kph",
    "dollar": r"dollars?",
    "euro": r"euros?",
    "times": r"times",
}
_SYMBOLS = {  # unlike words, their case matters: K isn't k
    "second": "s",
    "hour": "h",
    "millimetre": "mm",
    "centimetre": "cm",
    "metre": "m",
    "kilometre": "km",
    "milligram": "mg",
    "gram": "g",
    "kilogram": "kg",
    "kelvin": "K",
    "astronomical unit": "AU",
    "light-year": "ly",
}
_UNITS = [
    (name, re.compile(rf"(?P<power>square |cubic )?(?:{words})(?!\w)", re.IGNORECASE))
    for name, words in _WORDS.items()
] + [
    (name, re.compile(rf"(?P<power>square |cubic )?{symbol}(?P<exponent>[23]?)(?!\w)"))
    for name, symbol in _SYMBOLS.items()
]
_PER = re.compile(r" ?/ ?| per ")
_TABLE_UNIT = re.compile(r"\(([^()]+)\) ?[:=]? ?$")
"""Fact sheets put the unit before the number: "Length of day (hrs) 2802.0"."""
_CURRENCIES = {"$": "dollar", "€": "euro"}

SIZES = {
    "second": ("time", Decimal(1)),
    "minute": ("time", Decimal(60)),
    "hour": ("time", Decimal(3600)),
    "day": ("time", Decimal(86400)),
    "metre": ("length", Decimal(1)),
    "kilometre": ("length", Decimal(1000)),
    "mile": ("length", Decimal("1609.344")),
    "gram": ("mass", Decimal(1)),
    "kilogram": ("mass", Decimal(1000)),
    "tonne": ("mass", Decimal(1_000_000)),
}
"""What each unit measures, and its size. This only helps explain a failure: a
converted number never supports a claim."""


def _unit_at(text: str, start: int) -> tuple[str, int] | None:
    """The unit at `start`, with any "per ..." part, and where it ends."""
    matches = [(m, name) for name, unit in _UNITS if (m := unit.match(text, start))]
    if not matches:
        return None
    match, name = max(matches, key=lambda found: found[0].end())
    groups = match.groupdict()
    power = (groups["power"] or "").strip().lower()
    power = {"2": "square", "3": "cubic"}.get(groups.get("exponent") or "", power)
    if power:
        name = f"{power} {name}"
    per = _PER.match(text, match.end())
    below = _unit_at(text, per.end()) if per else None
    return (f"{name}/{below[0]}", below[1]) if below else (name, match.end())


# --- Numbers ---

_ONES = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_SMALL = {word: n for n, word in enumerate(_ONES)} | {
    word: 10 * n for n, word in enumerate(_TENS, start=2)
}
_LARGE = {
    "hundred": 100,
    "thousand": 10**3,
    "million": 10**6,
    "billion": 10**9,
    "trillion": 10**12,
}
_MULTIPLES = {"twice": 2, "double": 2, "triple": 3}

_WORD = "|".join([*_SMALL, *_LARGE])
_NUMBER = re.compile(
    # Digits inside a name (WASP-39, CO2) aren't a number, but those of a range are.
    r"(?<![\w.])(?<![a-z]-)(?:(?P<sign>(?<!\w)-|\bminus ))?(?P<currency>[$€])?"
    r"(?P<digits>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    rf"(?:[ -]?(?P<scale>{'|'.join(_LARGE)})\b)?"
    r"|(?P<minus>\bminus )?"
    rf"\b(?P<words>(?:{_WORD})(?:(?:[ -]|(?<=hundred) and |(?<=thousand) and )"
    rf"(?:{_WORD}))*)\b"
    rf"|\b(?P<multiple>{'|'.join(_MULTIPLES)})\b"
    r"|\b(?P<half>half)\b",
    re.IGNORECASE,
)
_RANGE = re.compile(r" ?- ?| to | and ")


def _spelled(words: str) -> Decimal:
    total = current = 0
    for word in re.findall(r"[a-z]+", words.lower()):
        if word in _SMALL:
            current += _SMALL[word]
        elif word == "hundred":
            current = (current or 1) * 100
        elif word in _LARGE:
            total += (current or 1) * _LARGE[word]
            current = 0
    return Decimal(total + current)


@dataclass(frozen=True)
class Quantity:
    """A number as written in a text, with its unit if it has a known one."""

    value: Decimal
    unit: str | None
    text: str
    start: int
    end: int

    def same_as(self, other: "Quantity") -> bool:
        return (self.value, self.unit) == (other.value, other.unit)

    def converts_to(self, other: "Quantity") -> bool:
        """Same amount in another unit, to 0.5%, whatever the sign."""
        if self.unit not in SIZES or other.unit not in SIZES:
            return False
        (kind, size), (other_kind, other_size) = SIZES[self.unit], SIZES[other.unit]
        mine, theirs = abs(self.value) * size, abs(other.value) * other_size
        return kind == other_kind and abs(mine - theirs) <= mine * Decimal("0.005")


def _parse(match: re.Match[str], text: str) -> Quantity | None:
    unit: str | None = None
    start, end = match.span()
    if match["digits"]:
        value = Decimal(match["digits"].replace(",", ""))
        value *= _LARGE.get((match["scale"] or "").lower(), 1)
        unit = _CURRENCIES.get(match["currency"] or "")
    elif match["words"]:
        value = _spelled(match["words"])
    elif match["multiple"]:
        value, unit = Decimal(_MULTIPLES[match["multiple"].lower()]), "times"
    else:
        value = Decimal("0.5")
    if match["sign"] or match["minus"]:
        value = -value
    if unit is None:
        gap = 1 if text[end : end + 1] in (" ", "-") else 0
        table = _TABLE_UNIT.search(text, 0, start)
        if found := _unit_at(text, end + gap):
            unit, end = found
        elif table and (found := _unit_at(table[1], 0)):
            unit = found[0]
    if (match["words"] or "").lower() == "one" and unit is None:
        return None  # "one of them"
    return Quantity(value, unit, text[start:end], start, end)


def quantities(text: str) -> tuple[Quantity, ...]:
    """Every number of one sentence, in order. In "3 to 15 km", both are in km."""
    found = [q for m in _NUMBER.finditer(text) if (q := _parse(m, text))]
    return tuple(_share_units(found, text))


def _share_units(found: list[Quantity], text: str) -> Iterator[Quantity]:
    for number, quantity in enumerate(found):
        after = found[number + 1] if number + 1 < len(found) else None
        if (
            after
            and quantity.unit is None
            and _RANGE.fullmatch(text, quantity.end, after.start)
        ):
            yield Quantity(
                quantity.value, after.unit, quantity.text, quantity.start, quantity.end
            )
        else:
            yield quantity
