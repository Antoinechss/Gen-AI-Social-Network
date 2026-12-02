"""Code rules, before any classifier: private data (a phone number, an email address or a
street address). OpenAI's model has no category for it. A rule scores 1 when it matches.
It will sometimes match what isn't private (a long number): that blocks only the comment,
with a reason, and a person can reword it."""

import re
from collections.abc import Mapping

PRIVATE_DATA = "private_data"

_PHONE = re.compile(r"(?<![\w.])(?:\+?\d[\s().-]?){9,15}(?![\w])")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_ADDRESS = re.compile(
    r"\b\d{1,5}\s+(?:[A-Za-z]+\s+){1,3}"
    r"(?:street|st|avenue|ave|road|rd|boulevard|blvd|lane|ln|drive|dr|rue|strasse)\b",
    re.IGNORECASE,
)


def rule_scores(text: str) -> Mapping[str, float]:
    if _EMAIL.search(text) or _PHONE.search(text) or _ADDRESS.search(text):
        return {PRIVATE_DATA: 1.0}
    return {}
