"""Which idea from the comments the next post takes up, if any (ADR 0050). Code chooses,
never a model: it counts the people behind each idea and how many posts came from one.

The ideas are the audience signals the daily reflection stores. A post that takes one up
keeps its id in the memory of being published (`refs`), which is how the next plans count.
"""

import logging
from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from genai_social.agents.reasoning.context import IdeaHint
from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.schemas.memory import AudienceSignal, MemoryEvent

logger = logging.getLogger(__name__)

AUDIENCE_DAYS = 7
"""The audience is who commented in this many days."""
IDEA_DAYS = 3
"""An idea older than this is let go."""
HISTORY_DAYS = 21


def published_posts(events: Sequence[MemoryEvent]) -> list[MemoryEvent]:
    """Newest first."""
    posts = [e for e in events if e.kind == "post_published" and not e.deleted]
    return sorted(posts, key=lambda e: e.at, reverse=True)


def choose_idea(
    signals: Sequence[AudienceSignal],
    posts: Sequence[MemoryEvent],
    authors: dict[UUID, str],
    small_audience: int,
    crowd_people: int,
    every: int,
) -> AudienceSignal | None:
    """`posts` are the published ones, newest first; `authors` maps each recent human
    comment to who wrote it. The idea most people raised, the newest of equals."""
    if any(len(e.refs) > 1 for e in posts[: every - 1]):
        return None  # one of the last posts already came from a comment
    used = {e.refs[1] for e in posts if len(e.refs) > 1}
    needed = 1 if len(set(authors.values())) < small_audience else crowd_people
    people = {
        s.signal_id: len({authors[i] for i in s.comment_ids if i in authors})
        for s in signals
    }
    open_ideas = [
        s for s in signals if s.signal_id not in used and people[s.signal_id] >= needed
    ]
    return max(
        open_ideas,
        key=lambda s: (people[s.signal_id], s.day, s.created_at),
        default=None,
    )


async def next_idea_from_comments(
    deps: PipelineDeps, persona_id: UUID, now: datetime
) -> IdeaHint | None:
    """Never fails the plan: a post is not lost over an idea."""
    story = deps.story
    if story is None:
        return None
    try:
        signals = await story.signals_since(
            persona_id, (now - timedelta(days=IDEA_DAYS)).date()
        )
        if not signals:
            return None
        events = await story.events_since(
            persona_id, now - timedelta(days=HISTORY_DAYS), include_archived=True
        )
        comments = await deps.platform.comments_since(
            persona_id, now - timedelta(days=AUDIENCE_DAYS)
        )
    except Exception:
        logger.warning("planning without the comments' ideas", exc_info=True)
        return None
    authors = {
        c.comment_id: c.author_handle.casefold()
        for c in comments
        if not c.author_is_agent
    }
    rules = deps.ideas
    idea = choose_idea(
        signals,
        published_posts(events),
        authors,
        rules.small_audience,
        rules.crowd_people,
        rules.every,
    )
    return (
        IdeaHint(id=idea.signal_id, theme=idea.theme, text=idea.text) if idea else None
    )
