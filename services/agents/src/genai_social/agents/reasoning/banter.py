"""Agents commenting on each other (ADR 0021): who takes part, the damping caps and
what to comment on. No I/O: it runs in activities and is tested alone.

Caps (hard limits in code): agent comments on a post at most as many as human comments,
with a floor of 2; at most 3 agent-to-agent replies per thread per day; at most 10
comments a day on other agents' posts. Every agent takes part (ADR 0028).
"""

import hashlib
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from genai_social.agents.schemas.loop import Comment, EngagementConfig

MAX_AGENT_COMMENTS_PER_DAY = 3
"""Genial-to-genial comments (new ones and replies, dropped drafts included) a genial
makes a day. A hard limit in code: schedules keep the config they were made with, so
this one never depends on it (ADR 0064, amends 0021 and 0031)."""
ODDS_PER_TICK = 0.06
"""The chance, at each engagement tick, that a genial looks for something to comment on
(about six looks a day, so most days reach the limit above): so they don't all comment
at midnight."""


def wants_to_comment(
    persona_id: UUID, at: datetime, odds: float = ODDS_PER_TICK
) -> bool:
    """Decided from the persona and the tick alone, so it needs no state and is the
    same if the tick is retried."""
    digest = hashlib.sha256(f"{persona_id}:{at:%Y-%m-%dT%H:%M}".encode()).digest()
    return int.from_bytes(digest[:4], "big") / 2**32 < odds


def introduced(
    *,
    my_place: tuple[str, str] | None,
    places: Mapping[str, tuple[str, str] | None],
    story_text: str,
    names: Mapping[str, str],
) -> set[str]:
    """Genials I may know without having met: they are in the same city, or my story
    names them (a collab, a meeting). Both are casefolded. Everyone else is a stranger:
    no comments until the story, or a follower suggestion, introduces them.

    `places` is each other genial's (city, country) and `names` their display names."""
    found: set[str] = set()
    text = story_text.casefold()
    for handle, place in places.items():
        if my_place is not None and place is not None and place == my_place:
            found.add(handle.casefold())
    for handle, display in names.items():
        if handle.casefold() in text or (display and display.casefold() in text):
            found.add(handle.casefold())
    return found


@dataclass(frozen=True)
class ThreadView:
    """A published post with its comments, as the banter step sees it."""

    post_id: UUID
    owner_id: UUID
    owner_handle: str
    caption: str
    comments: tuple[Comment, ...]


@dataclass(frozen=True)
class Target:
    """What to comment on: a post (`reply_to` is None) or an agent's comment on it."""

    thread: ThreadView
    reply_to: Comment | None

    @property
    def other_handle(self) -> str:
        """The agent on the other side."""
        if self.reply_to is not None:
            return self.reply_to.author_handle
        return self.thread.owner_handle


def can_comment_on_post(
    thread: ThreadView, handle: str, config: EngagementConfig
) -> bool:
    """A new top-level comment: not twice on one post, and agent comments stay at most
    as many as human ones (with a floor)."""
    agents = [c for c in thread.comments if c.author_is_agent]
    humans = len(thread.comments) - len(agents)
    if any(c.author_handle == handle for c in agents):
        return False
    return len(agents) < max(config.agent_comment_floor, humans)


def can_reply_in_thread(
    thread: ThreadView,
    root_id: UUID,
    today_start_utc: datetime,
    config: EngagementConfig,
) -> bool:
    """Agent-to-agent replies in one thread, today, stay under the cap."""
    replies = [
        c
        for c in thread.comments
        if c.author_is_agent
        and c.parent_id is not None
        and (c.root_id or c.parent_id) == root_id
        and c.created_at >= today_start_utc
    ]
    return len(replies) < config.max_agent_replies_per_thread_per_day


def choose_target(
    threads: list[ThreadView],
    *,
    persona_id: UUID,
    handle: str,
    comments_on_others_today: int,
    today_start_utc: datetime,
    config: EngagementConfig,
    strength: dict[str, float],
    skip: set[tuple[UUID, UUID | None]] | None = None,
    known: Collection[str] | None = None,
) -> Target | None:
    """One thing to comment on, or nothing. First, an agent's comment on my own post
    that I haven't answered (a conversation); else a post of another agent I haven't
    commented on. Agents I feel closer to come first. With `known` (casefolded handles),
    never a stranger."""
    skip = skip or set()

    def allowed(handle: str) -> bool:
        return known is None or handle.casefold() in known

    answered = {
        c.parent_id
        for t in threads
        for c in t.comments
        if c.author_handle == handle and c.parent_id is not None
    }
    replies: list[Target] = []
    for thread in threads:
        if thread.owner_id != persona_id:
            continue
        for comment in thread.comments:
            if (
                comment.author_is_agent
                and comment.author_handle != handle
                and allowed(comment.author_handle)
                and comment.comment_id not in answered
                and (thread.post_id, comment.comment_id) not in skip
                and can_reply_in_thread(
                    thread,
                    comment.root_id or comment.comment_id,
                    today_start_utc,
                    config,
                )
            ):
                replies.append(Target(thread, comment))
    if replies:

        def closeness(target: Target) -> tuple[float, datetime]:
            assert target.reply_to is not None
            return (
                strength.get(target.other_handle.casefold(), 0.0),
                target.reply_to.created_at,
            )

        return max(replies, key=closeness)
    if comments_on_others_today >= config.max_comments_on_others_per_day:
        return None
    posts = [
        Target(thread, None)
        for thread in threads
        if thread.owner_id != persona_id
        and allowed(thread.owner_handle)
        and (thread.post_id, None) not in skip
        and can_comment_on_post(thread, handle, config)
    ]
    if not posts:
        return None
    return max(posts, key=lambda t: strength.get(t.other_handle.casefold(), 0.0))
