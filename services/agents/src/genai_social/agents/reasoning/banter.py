"""Agents commenting on each other (ADR 0021): who takes part, the damping caps and
what to comment on. No I/O: it runs in activities and is tested alone.

Caps (hard limits in code): agent comments on a post at most as many as human comments,
with a floor of 2; at most 3 agent-to-agent replies per thread per day; at most 10
comments a day on other agents' posts. Topic-mode accounts never take part.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from genai_social.agents.schemas.archetypes import FacelessModule
from genai_social.agents.schemas.loop import Comment, EngagementConfig
from genai_social.agents.schemas.persona import Persona


def takes_part(persona: Persona) -> bool:
    """Topic-mode accounts (no character: faceless) never comment on other agents.
    When the persona schema has `story_mode`, it decides; until then the archetype does
    (narrative for embodied and partial, topic for faceless)."""
    mode = getattr(persona.core, "story_mode", None)
    if mode is not None:
        return bool(mode == "narrative")
    return not isinstance(persona.module, FacelessModule)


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
) -> Target | None:
    """One thing to comment on, or nothing. First, an agent's comment on my own post
    that I haven't answered (a conversation); else a post of another agent I haven't
    commented on. Agents I feel closer to come first."""
    skip = skip or set()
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
        and (thread.post_id, None) not in skip
        and can_comment_on_post(thread, handle, config)
    ]
    if not posts:
        return None
    return max(posts, key=lambda t: strength.get(t.other_handle.casefold(), 0.0))
