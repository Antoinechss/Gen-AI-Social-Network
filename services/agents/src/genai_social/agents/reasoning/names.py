"""Names that a new person of a story can't have (#576): another genial's, one of the
people who comment, or a side character of another genial's life (ADR 0081), so that a
follower never takes a side character for someone they know."""

import logging
import re
from collections.abc import Iterable, Sequence
from datetime import timedelta

from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.schemas.persona import Persona

logger = logging.getLogger(__name__)

COMMENTER_DAYS = 30
"""How far back the people who comment are counted."""
MIN_LETTERS = 3
_WORD = re.compile(r"[a-zà-ÿ]+")


def handle_names(handle: str) -> set[str]:
    """The words of a handle that could be a first name: "lou.loves" gives lou and loves."""
    return {w for w in _WORD.findall(handle.casefold()) if len(w) >= MIN_LETTERS}


async def others_cast(deps: PipelineDeps, persona: Persona) -> frozenset[str]:
    """The first names of the side characters of the other genials' lives, casefolded
    (ADR 0081). Never fails: none if they can't be read."""
    if deps.story is None:
        return frozenset()
    names: set[str] = set()
    try:
        for other in await deps.personas.all():
            if other.core.id == persona.core.id:
                continue
            for person in await deps.story.side_characters(other.core.id):
                if person.key.split():
                    names.add(person.key.split()[0].casefold())
    except Exception:
        logger.warning("names checked without the other genials' people", exc_info=True)
    return frozenset(names)


async def names_taken(deps: PipelineDeps, persona: Persona) -> frozenset[str]:
    """Other genials' first names and the first names of the people of their lives, and
    the words of the handles of the people who commented on this genial lately,
    casefolded. Never fails: nothing is taken if it can't be read."""
    taken: set[str] = set(await others_cast(deps, persona))
    try:
        for other in await deps.personas.all():
            if other.core.id != persona.core.id and other.core.display_name.split():
                taken.add(other.core.display_name.split()[0].casefold())
                taken |= handle_names(other.core.handle)
        since = deps.clock() - timedelta(days=COMMENTER_DAYS)
        for comment in await deps.platform.comments_since(persona.core.id, since):
            if not comment.author_is_agent:
                taken |= handle_names(comment.author_handle)
    except Exception:
        logger.warning("names checked without the commenters", exc_info=True)
    return frozenset(taken)


def clashes(
    people: Sequence[str], taken: frozenset[str], known: Iterable[str]
) -> list[str]:
    """The new people of a plan whose first name is taken. Someone the story already knows
    keeps their name."""
    old = {n.split()[0].casefold() for n in known if n.split()}
    found = []
    for person in people:
        first = person.lstrip("@").split()[0] if person.strip() else ""
        if first and first.casefold() in taken and first.casefold() not in old:
            found.append(first)
    return list(dict.fromkeys(found))
