"""A genial's family and past are what its file and its published posts say, never what a
comment or a nudge adds (ADR 0056). Word checks, on purpose: they catch the plain cases
(a relative, a childhood) and leave the rest to the models' checks."""

import re

_RELATIVES = (
    r"mother|mom|mum|mama|father|dad|papa|sister|brother|grandmother|grandma|grandfather|"
    r"grandpa|grandparents?|grandson|granddaughter|grandnephew|grandniece|aunt|uncle|"
    r"cousin|parents?|family|wife|husband|son|daughter|kids?|children|nephew|niece|"
    r"in-laws?|ex"
)
_PAST = (
    r"grew up|growing up|childhood|when i was (?:a |little |very )?"
    r"(?:kid|child|little|young|small|boy|girl)|as a kid|as a child"
)
_OWN = re.compile(rf"\b(my|our)\s+(?:[\w'-]+\s+)?({_RELATIVES})\b", re.IGNORECASE)
_YOURS = re.compile(rf"\b(your)\s+(?:[\w'-]+\s+)?({_RELATIVES})\b", re.IGNORECASE)
_INVENTED = re.compile(rf"\b({_RELATIVES})\b|\b({_PAST})\b", re.IGNORECASE)


def _has(word: str, sources: str) -> bool:
    return re.search(rf"\b{re.escape(word)}", sources, re.IGNORECASE) is not None


def accepted_kin(reply: str, sources: str, comment: str = "") -> tuple[str, ...]:
    """The "my sister" or "your brother" of a reply, when the genial's definition and facts
    (`sources`, never the comments) have no such relative: a possessive accepts what a comment
    claimed. "Your sister" is fine when the person wrote "my sister" themselves."""
    found: list[str] = []
    for match in _OWN.finditer(reply):
        word = match.group(2).casefold()
        if not _has(word, sources):
            found.append(match.group(0))
    for match in _YOURS.finditer(reply):
        word = match.group(2).casefold()
        said_by_them = re.search(
            rf"\bmy\s+(?:[\w'-]+\s+)?{word}\b", comment, re.IGNORECASE
        )
        if not _has(word, sources) and not said_by_them:
            found.append(match.group(0))
    return tuple(dict.fromkeys(found))


def invented_kin(text: str, sources: str) -> tuple[str, ...]:
    """The relatives and the childhood a text gives the genial that nothing it was made from
    says: what a nudge or an idea must not add (it becomes something that happens today)."""
    found = []
    for match in _INVENTED.finditer(text):
        word = (match.group(1) or match.group(2)).casefold()
        if not _has(word, sources):
            found.append(word)
    return tuple(dict.fromkeys(found))
