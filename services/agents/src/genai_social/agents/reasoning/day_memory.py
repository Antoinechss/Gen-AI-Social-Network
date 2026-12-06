"""What a day's reflection writes into the layered memory (ADR 0019): the day summary,
the audience signals and what the persona learned about regular commenters.

The model's output is checked against what actually happened: a signal or a note may only
cite comments that were in the digest, and a note's username must be the author of one of
them. Everything derived from a comment keeps its id, so a person's deletion can erase it.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from genai_social.agents.reasoning.ports import StoryStore
from genai_social.agents.schemas.engagement import MAX_SIGNALS, DailyReflection
from genai_social.agents.schemas.loop import Comment
from genai_social.agents.schemas.memory import (
    DaySummary,
    NewRelationship,
    NewSignal,
)

STRENGTH_PER_COMMENT = 0.05
MIN_SIGNAL_PEOPLE = 3
"""A signal needs this many different people: with a tiny audience, one or two
comments are never what the audience wants (ADR 0031)."""


async def remember_day(
    story: StoryStore,
    persona_id: UUID,
    reflection: DailyReflection,
    comments: Sequence[Comment],
    event_ids: Sequence[UUID],
    at: datetime,
) -> None:
    """Idempotent: running it twice for the same day adds nothing the second time."""
    human = {c.comment_id: c for c in comments if not c.author_is_agent}
    day = at.date()
    used: set[UUID] = set()

    # Signals: one to three per day, each with the comments behind it.
    existing = await story.signals_since(persona_id, day)
    taken = [s for s in existing if s.day == day]
    for draft in reflection.signals:
        if len(taken) >= MAX_SIGNALS:
            break
        ids = tuple(i for i in dict.fromkeys(draft.comment_ids) if i in human)
        people = {human[i].author_handle.casefold() for i in ids}
        if len(people) < MIN_SIGNAL_PEOPLE:
            continue
        if not ids or any(set(ids) <= set(s.comment_ids) for s in taken):
            continue
        made = await story.add_signal(
            persona_id,
            NewSignal(day=day, theme=draft.theme, text=draft.text, comment_ids=ids),
        )
        taken.append(made)
        used.update(ids)

    # What it learned about regular commenters (no extra model call).
    for note in reflection.people:
        mine = tuple(
            i
            for i in dict.fromkeys(note.comment_ids)
            if i in human
            and human[i].author_handle.casefold() == note.username.casefold()
        )
        if not mine:
            continue
        found = await story.relationships_among(persona_id, [note.username])
        before = next(
            (
                r
                for r in found
                if r.kind == "human" and r.key.casefold() == note.username.casefold()
            ),
            None,
        )
        seen = set(before.comment_ids) if before else set()
        new = [i for i in mine if i not in seen]
        if before is not None and not new:
            continue
        strength = min(
            1.0, (before.strength if before else 0.0) + STRENGTH_PER_COMMENT * len(new)
        )
        await story.save_relationship(
            persona_id,
            NewRelationship(
                kind="human",
                key=before.key if before else note.username,
                relation=note.relation,
                strength=max(strength, 0.1),
                summary=note.summary,
                comment_count=(before.comment_count if before else 0) + len(new),
                moments=before.moments if before else (),
                comment_ids=(*(before.comment_ids if before else ()), *new),
            ),
            "reflection",
        )
        used.update(mine)

    # The day summary, last: it names what it used.
    if reflection.day_summary and reflection.day_summary.strip():
        await story.save_day_summary(
            persona_id,
            DaySummary(
                day=day,
                text=reflection.day_summary.strip(),
                sources=tuple(event_ids),
                comment_ids=tuple(sorted(human, key=str)),
            ),
        )


def week_to_compress(at: datetime) -> tuple[datetime, datetime]:
    """The last whole week (Monday to Monday, UTC) before `at`."""
    start_of_day = at.replace(hour=0, minute=0, second=0, microsecond=0)
    this_monday = start_of_day - timedelta(days=start_of_day.weekday())
    return this_monday - timedelta(days=7), this_monday
