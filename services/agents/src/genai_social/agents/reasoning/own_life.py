"""A genial lives its own life, and sees what it has been repeating (ADR 0055).

Nothing here picks a kind of moment, a place or a theme for the genial: the prompts only say
that a life has all of them, the genial looks at a neutral view of its last posts and says
what it has been repeating, and code only notices when a kind or an ending comes back too
often, and says so. It never says what to do instead."""

from collections.abc import Sequence

from genai_social.agents.schemas.loop import PostPlan
from genai_social.agents.schemas.memory import LOOKED_BACK, PostNote

LIFE_LINE = (
    "A life has all kinds of moments, good, tender, boring, proud, difficult and funny, "
    "and most of them don't go wrong."
)
"""The only thing the prompts say about what a post is like (owner, 2026-12-17). No list
of examples to copy."""
LOOK_BACK = (
    "Before you plan, look at your last posts (data): what each was like. Write "
    "looking_back first, in one line: what have I been repeating, and what do I feel like "
    "doing now? Then plan from your own answer."
)
KIND_WINDOW = 5
KIND_MOST = 3
"""One kind of moment in this many of the last posts, this one included, is too many."""
ENDING_RUN = 2
"""A post that ends like each of the last two is asked about."""


def make_note(plan: PostPlan) -> PostNote:
    """What a published post was like."""
    return PostNote(
        kind=plan.kind,
        mood=plan.mood.strip(),
        place=plan.place.strip(),
        people=tuple(p.strip() for p in plan.people if p.strip()),
        ending=plan.ending,
    )


def _line(note: PostNote) -> str:
    parts = [
        f"kind: {note.kind or 'unknown'}",
        f"mood: {note.mood or 'unknown'}",
        f"place: {note.place or 'unknown'}",
        f"people: {', '.join(note.people) or 'nobody else'}",
        f"ended: {note.ending or 'unknown'}",
    ]
    return "- " + "; ".join(parts)


def view(notes: Sequence[PostNote]) -> str:
    """A short, neutral view of the last posts, newest first. Empty for a new genial."""
    if not notes:
        return ""
    lines = "\n".join(_line(n) for n in reversed(notes[-LOOKED_BACK:]))
    return f"How your last posts were, newest first:\n{lines}\n"


def repeated(plan: PostPlan, notes: Sequence[PostNote]) -> list[str]:
    """What this plan would repeat: a kind of moment in too many of the last posts, or an
    ending that came last time and the time before. It says what is repeated, never what
    to do instead."""
    found: list[str] = []
    before = notes[-(KIND_WINDOW - 1) :]
    if plan.kind and sum(n.kind == plan.kind for n in before) + 1 >= KIND_MOST:
        found.append(
            f"it would make {KIND_MOST} of your last {KIND_WINDOW} posts a {plan.kind} "
            "moment"
        )
    last = notes[-ENDING_RUN:]
    if (
        plan.ending
        and len(last) == ENDING_RUN
        and all(n.ending == plan.ending for n in last)
    ):
        found.append(f"it ends in {plan.ending}, like your last {ENDING_RUN} posts")
    return found
