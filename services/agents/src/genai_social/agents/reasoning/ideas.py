"""Which idea from the comments the next post takes up, if any (ADR 0050). Code chooses,
never a model: it counts the people behind each idea and how many posts came from one.

The ideas are the audience signals the daily reflection stores. A post that takes one up
keeps its id in the memory of being published (`refs`), which is how the next plans count.
"""

import logging
import re
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from uuid import UUID

from genai_social.agents.reasoning.context import IdeaHint
from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.schemas.memory import AudienceSignal, MemoryEvent, NewSignal

logger = logging.getLogger(__name__)

AUDIENCE_DAYS = 7
"""The audience is who commented in this many days."""
IDEA_DAYS = 3
"""An idea older than this is let go."""
HISTORY_DAYS = 21
_CRAVING = re.compile(
    r"catch\s?-?phrase|tag\s?-?line|trade\s?-?mark|signature|\btics?\b|\bmotto\b|"
    r"\b(?:say|shout|yell|scream|chant)\w*\b.{0,30}\bagain\b|\bwhere\b.{0,30}\b(?:is|are|went|gone)\b|what happened to\b",
    re.IGNORECASE,
)
"""What asks for the genial's old self back: a catchphrase, a tic, an object, a question about
the past. It is no idea for a post."""


def asks_for_dropped(signal: AudienceSignal, dropped: Sequence[str]) -> bool:
    """Whether an idea asks for what the character file dropped (ADR 0056): a catchphrase,
    a tic, a signature object. The owner's nudge is never checked: it passes."""
    text = f"{signal.theme} {signal.text}"
    if _CRAVING.search(text):
        return True
    words = set(re.findall(r"[a-z']+", text.casefold()))
    for phrase in dropped:
        found = re.findall(r"[a-z']+", phrase.casefold())
        if found and found[-1] in words:
            return True
    return False


_PRESUMES = re.compile(
    r"\b(?:promis\w*|told|said|says|remember\w*|used to|before|again|still|owes?|owed|"
    r"waiting|admits?|back then|your|his|her|their)\b",
    re.IGNORECASE,
)
"""Words with which an idea takes something about the genial's life as given."""
_NAME = re.compile(r"[A-ZÀ-ÖØ-Þ][\w'’-]{2,}")
OWN_KINDS = frozenset({"post_published", "nudge", "other"})
"""What the genial's own story holds: its posts, its owner's nudges, its life. Never what
commenters or its replies said."""


def names_in(text: str) -> list[str]:
    """Capitalised words that don't start a sentence: the names an idea uses."""
    found = []
    for match in _NAME.finditer(text):
        before = text[: match.start()].rstrip()
        if before and not before.endswith((".", "!", "?", ":", '"', "(")):
            found.append(match.group().rstrip("'’-"))
    return found


def claims_about(
    signal: NewSignal, known: str, comments: Mapping[UUID, str] | None = None
) -> bool:
    """Whether an idea takes as given something of the genial's life that its own story
    doesn't hold (ADR 0050): "share the Rocco photo you promised" when it has no Rocco. Such
    an idea is a commenter's claim, never a topic: a post about it would make it true.
    `comments` are the words behind it: an idea said in a neutral way still rests on what
    they take as given (ADR 0072)."""
    words = set(re.findall(r"[\w'’-]+", known.casefold()))
    idea = f"{signal.theme}. {signal.text}"
    new = [n for n in names_in(idea) if n.casefold() not in words]
    if not new:
        return False
    said = [(comments or {}).get(i, "") for i in signal.comment_ids]
    return bool(_PRESUMES.search(idea)) or any(
        _PRESUMES.search(text) and any(n.casefold() in text.casefold() for n in new)
        for text in said
    )


def own_words(events: Sequence[MemoryEvent], known: str) -> str:
    """What a genial's own story holds: its file, then its posts and nudges."""
    return " ".join(
        [known, *(e.text for e in events if e.kind in OWN_KINDS and not e.deleted)]
    )


def people_behind(signal: AudienceSignal, authors: dict[UUID, str]) -> int:
    return len({authors[i] for i in signal.comment_ids if i in authors})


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
    deps: PipelineDeps,
    persona_id: UUID,
    now: datetime,
    dropped: Sequence[str] = (),
    known: str = "",
) -> IdeaHint | None:
    """Never fails the plan: a post is not lost over an idea. `known` is the genial's own
    file: with its posts and nudges, what an idea may take as given."""
    story = deps.story
    if story is None:
        return None
    try:
        signals = await story.signals_since(
            persona_id, (now - timedelta(days=IDEA_DAYS)).date()
        )
        signals = tuple(s for s in signals if not asks_for_dropped(s, dropped))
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
    own = own_words(events, known)
    said = {c.comment_id: c.text for c in comments}
    claims = [s for s in signals if claims_about(s, own, said)]
    for claim in claims:
        logger.info("idea left out, a claim about the genial: %s", claim.theme)
    signals = tuple(s for s in signals if s not in claims)
    if not signals:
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
    if idea is None:
        return None
    return IdeaHint(
        id=idea.signal_id,
        theme=idea.theme,
        text=idea.text,
        people=people_behind(idea, authors),
    )
