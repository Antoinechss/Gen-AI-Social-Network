"""Every post brings something new (ADR 0031). Pure functions: code checks what the
prompts ask for, so a repeat is planned again instead of published.

Similarity is a word overlap, on purpose: it needs no model call and no embedding, and
errs on the side of replanning once (never of losing the post)."""

import re
from collections.abc import Iterable, Sequence

from genai_social.agents.schemas.loop import PostPlan

STOP = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "for",
        "from",
        "had",
        "has",
        "have",
        "her",
        "his",
        "i",
        "in",
        "into",
        "is",
        "it",
        "its",
        "just",
        "me",
        "my",
        "of",
        "on",
        "or",
        "our",
        "so",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "they",
        "this",
        "to",
        "up",
        "us",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "you",
        "your",
        "about",
        "after",
        "again",
        "all",
        "also",
        "been",
        "more",
        "most",
        "not",
        "now",
        "only",
        "out",
        "over",
        "some",
        "than",
        "too",
        "very",
    ]
)
SAME_TOPIC = 0.4
"""Share of the words two topics have in common from which they are the same one."""
REFLECTION = "reflection"
REFLECTIVE_IN_A_ROW = 5
"""At most one post in this many is a reflection."""
BEAT_KEY = "[beat: "


def words(text: str) -> frozenset[str]:
    found = (w.strip("'") for w in re.findall(r"[a-z][a-z']+", text.casefold()))
    return frozenset(w.removesuffix("s") for w in found if w and w not in STOP)


def overlap(a: str, b: str) -> float:
    """Shared share of the shorter text's words, from 0 to 1."""
    wa, wb = words(a), words(b)
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / min(len(wa), len(wb))


def repeats(
    text: str, earlier: Iterable[str], threshold: float = SAME_TOPIC
) -> str | None:
    """The earlier text this one repeats, if any."""
    return next((e for e in earlier if overlap(text, e) >= threshold), None)


def plan_text(plan: PostPlan) -> str:
    return plan.topic


def plan_problems(
    plan: PostPlan, recent_topics: Sequence[str], recent_beats: Sequence[str]
) -> list[str]:
    """Why a plan shouldn't be written: it leads with what the last post led with, or
    it is a reflection too soon after another. `recent_*` are newest first."""
    problems: list[str] = []
    if recent_topics and (
        repeated := repeats(plan_text(plan), recent_topics[:1], SAME_TOPIC)
    ):
        problems.append(
            f"it leads with the same object or theme as your last post ({repeated!r}): "
            "bring something new, a new event, person, place or problem"
        )
    window = recent_beats[: REFLECTIVE_IN_A_ROW - 1]
    if plan.beat == REFLECTION and REFLECTION in window:
        problems.append(
            "it is a reflection, but one of your last four posts was: this one must be "
            "something that happens (an event, a mishap, a decision, a meeting)"
        )
    return problems


def beat_of(event_text: str) -> str | None:
    """The beat written into a 'Published a post' memory event."""
    if BEAT_KEY not in event_text:
        return None
    return event_text.split(BEAT_KEY, 1)[1].split("]", 1)[0].strip() or None
