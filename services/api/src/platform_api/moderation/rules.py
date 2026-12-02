"""Code rules, before any classifier: private data (a phone number, an email address or a
street address). OpenAI's model has no category for it. A rule scores 1 when it matches.
It will sometimes match what isn't private (a long number): that blocks only the comment,
with a reason, and a person can reword it."""

import re

from platform_api.moderation.verdict import Verdict

PRIVATE_DATA = "private_data"

_PHONE = re.compile(r"(?<![\w.,])\+?\d(?:[\s().-]?\d){8,14}(?![\w])")
_THOUSANDS = re.compile(r"\d{1,3}(?:[.,\s]\d{3}){2,}")
_YEARS = re.compile(r"(?:(?:19|20)\d\d[\s,.-]*){2,}")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# A number, a capitalised name, and a street word: "12 Baker Street". Not "a 10 minute
# drive", and not "3 guys in the street".
_ADDRESS = re.compile(
    r"\b\d{1,5}\s+(?:[A-Z][a-z]+\s+){1,3}"
    r"(?i:street|st|avenue|ave|boulevard|blvd|road|rd|lane|ln|drive|dr)\b"
    r"|(?i:\b\d{1,5},?\s+(?:rue|avenue|boulevard|place|strasse)\s+(?:de |du |des |la |l')?[a-z]+)"
)


def _phone(text: str) -> bool:
    for found in _PHONE.finditer(text):
        digits = found[0]
        if _THOUSANDS.fullmatch(digits) or _YEARS.fullmatch(digits):
            continue  # 1,000,000,000 or 2024 2025 2026
        return True
    return False


def private_data(text: str) -> Verdict | None:
    """A block, if the text has private data in it."""
    if _EMAIL.search(text) or _phone(text) or _ADDRESS.search(text):
        return Verdict(
            "block",
            (PRIVATE_DATA,),
            "Don't share someone's private data, such as a phone number or an address.",
        )
    return None
