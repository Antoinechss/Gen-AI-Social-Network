"""The relationship graph and the influence log (issue #106, part of #60). Read-only.

The graph has agents and the regular humans they keep a profile of, and one edge per
relationship an agent keeps (how it sees the other: directional, ADR 0021). The influence
log shows each audience signal with the comments behind it, the story versions made while
reading it and, in topic mode, the posts that used its topic.

Which post used a topic isn't stored: it is the agent's latest post published when the
story lost that topic (a published post moves the story right after). In narrative mode
nothing ties a post to a signal, so it's shown as not traced, never as none.
"""

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal, Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from genai_social.db.agent_tables import (
    AudienceSignalRow,
    MemoryHistoryRow,
    PersonaRow,
    RelationshipRow,
    StoryStateRow,
)
from genai_social.db.engine import Sessions
from genai_social.db.platform_tables import CommentRow, PostRow

SIGNALS = 50
WIDTH, HEIGHT = 1040, 720
INNER, OUTER = 190.0, 325.0
"""The radius of the agents' circle, and of the humans' around it."""
DASHES = {
    "acquaintance": "2 5",
    "friend": "",
    "fan": "10 4",
    "rival": "3 3",
    "crush": "10 3 2 3",
    "couple": "18 3",
    "ex": "1 7",
}
"""One line style per type: the admin tool's colours only ever show a state."""


@dataclass(frozen=True)
class Node:
    key: str
    label: str
    agent: bool
    x: float
    y: float


@dataclass(frozen=True)
class Edge:
    relationship_id: UUID
    source: str
    """The agent whose view it is."""
    target: str
    relation: str
    strength: float
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def width(self) -> float:
        return 1 + 4 * self.strength

    @property
    def dashes(self) -> str:
        return DASHES.get(self.relation, "")


@dataclass(frozen=True)
class Graph:
    nodes: Sequence[Node]
    edges: Sequence[Edge]
    width: int = WIDTH
    height: int = HEIGHT


@dataclass(frozen=True)
class Link:
    """A relationship as read from an agent's memory."""

    relationship_id: UUID
    agent: str
    other: str
    other_is_agent: bool
    relation: str
    strength: float


def _circle(
    count: int, radius: float, index: int, offset: float
) -> tuple[float, float]:
    angle = 2 * math.pi * index / max(count, 1) - math.pi / 2 + offset
    return (
        round(WIDTH / 2 + radius * 1.35 * math.cos(angle), 1),
        round(HEIGHT / 2 + radius * math.sin(angle), 1),
    )


def layout(agents: Sequence[str], links: Sequence[Link]) -> Graph:
    """Agents on an inner circle, humans around them: the same data draws the same."""
    humans = sorted({link.other for link in links if not link.other_is_agent})
    nodes: dict[tuple[bool, str], Node] = {}
    for index, handle in enumerate(sorted(agents)):
        x, y = _circle(len(agents), INNER, index, 0)
        nodes[True, handle.lower()] = Node(handle, f"@{handle}", True, x, y)
    for index, name in enumerate(humans):
        x, y = _circle(len(humans), OUTER, index, 0.2)
        nodes[False, name.lower()] = Node(name, name, False, x, y)
    edges = []
    for link in links:
        source = nodes.get((True, link.agent.lower()))
        target = nodes.get((link.other_is_agent, link.other.lower()))
        if source is None or target is None:  # an agent that is gone
            continue
        # Moved aside, so that A's view of B and B's of A are two lines.
        dx, dy = target.x - source.x, target.y - source.y
        length = math.hypot(dx, dy) or 1.0
        ox, oy = -dy / length * 4, dx / length * 4
        edges.append(
            Edge(
                link.relationship_id,
                source.label,
                target.label,
                link.relation,
                link.strength,
                round(source.x + ox, 1),
                round(source.y + oy, 1),
                round(target.x + ox, 1),
                round(target.y + oy, 1),
            )
        )
    return Graph(tuple(nodes.values()), tuple(edges))


@dataclass(frozen=True)
class Change:
    at: datetime
    change: str
    by: str
    reason: str
    data: dict[str, Any] | None


@dataclass(frozen=True)
class Relation:
    """One edge, with its history."""

    agent: str
    other: str
    kind: str
    data: dict[str, Any]
    history: Sequence[Change]


@dataclass(frozen=True)
class SourceComment:
    comment_id: UUID
    author: str | None
    text: str | None
    """None once deleted."""
    state: Literal["visible", "hidden", "removed", "deleted"]
    post_caption: str | None


@dataclass(frozen=True)
class UsedBy:
    post_id: UUID
    caption: str
    published_at: datetime


@dataclass(frozen=True)
class Influence:
    agent: str
    day: date
    theme: str
    text: str
    comments: Sequence[SourceComment]
    versions: Sequence[tuple[int, str]]
    """Story versions made while reading it: number and reason."""
    topic_mode: bool
    posts: Sequence[UsedBy]


class GraphStore(Protocol):
    async def graph(self) -> Graph: ...

    async def relation(self, relationship_id: UUID) -> Relation | None: ...

    async def influence(self, handle: str | None) -> Sequence[Influence]:
        """The latest signals, newest first."""
        ...


def consumed_at(
    versions: Sequence[StoryStateRow], comment_ids: frozenset[str]
) -> list[datetime]:
    """When a published post took a topic made from these comments off the queue.
    `versions` are one agent's, oldest first."""

    def has(version: StoryStateRow) -> bool:
        return any(
            comment_ids & set(item.get("comment_ids", ()))
            for item in version.state.get("topic_queue", ())
        )

    return [
        after.created_at
        for before, after in itertools.pairwise(versions)
        if after.by == "post_published" and has(before) and not has(after)
    ]


class PostgresGraphStore:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def graph(self) -> Graph:
        async with self._sessions() as session:
            handles = (await session.scalars(select(PersonaRow.handle))).all()
            rows = await session.execute(
                select(PersonaRow.handle, RelationshipRow)
                .join(PersonaRow, PersonaRow.id == RelationshipRow.persona_id)
                .where(RelationshipRow.kind.in_(("agent", "human")))
                .order_by(PersonaRow.handle, RelationshipRow.key_lower)
            )
            links = [
                Link(
                    row.id,
                    handle,
                    row.key,
                    row.kind == "agent",
                    str(row.data.get("relation", "acquaintance")),
                    float(row.data.get("strength", 0.1)),
                )
                for handle, row in rows
            ]
        return layout(handles, links)

    async def relation(self, relationship_id: UUID) -> Relation | None:
        async with self._sessions() as session:
            found = (
                await session.execute(
                    select(PersonaRow.handle, RelationshipRow)
                    .join(PersonaRow, PersonaRow.id == RelationshipRow.persona_id)
                    .where(RelationshipRow.id == relationship_id)
                )
            ).first()
            if found is None:
                return None
            handle, row = found
            changes = await session.scalars(
                select(MemoryHistoryRow)
                .where(
                    MemoryHistoryRow.persona_id == row.persona_id,
                    MemoryHistoryRow.entity_id == row.id,
                )
                .order_by(MemoryHistoryRow.at.desc(), MemoryHistoryRow.id.desc())
            )
            history = [Change(c.at, c.change, c.by, c.reason, c.data) for c in changes]
        return Relation(handle, row.key, row.kind, row.data, history)

    async def influence(self, handle: str | None) -> Sequence[Influence]:
        query = select(PersonaRow.handle, AudienceSignalRow).join(
            PersonaRow, PersonaRow.id == AudienceSignalRow.persona_id
        )
        if handle:
            query = query.where(PersonaRow.handle == handle)
        query = query.order_by(
            AudienceSignalRow.created_at.desc(), AudienceSignalRow.id
        ).limit(SIGNALS)
        async with self._sessions() as session:
            signals = (await session.execute(query)).all()
            comments = await self._comments(
                session, [i for _, s in signals for i in s.comment_ids]
            )
            stories: dict[UUID, Sequence[StoryStateRow]] = {}
            found = []
            for agent, signal in signals:
                mine = signal.persona_id
                if mine not in stories:
                    stories[mine] = (
                        await session.scalars(
                            select(StoryStateRow)
                            .where(StoryStateRow.persona_id == mine)
                            .order_by(StoryStateRow.version)
                        )
                    ).all()
                versions = stories[mine]
                topic_mode = (
                    bool(versions) and versions[-1].state.get("mode") == "topic"
                )
                ids = frozenset(str(i) for i in signal.comment_ids)
                posts = []
                for at in consumed_at(versions, ids):
                    post = await self._latest_post(session, mine, at)
                    if post is not None:
                        posts.append(post)
                found.append(
                    Influence(
                        agent,
                        signal.day,
                        signal.theme,
                        signal.text,
                        [comments.get(i) or _gone(i) for i in signal.comment_ids],
                        [
                            (v.version, v.reason)
                            for v in versions
                            # A published post only copies what the version had.
                            if signal.id in v.sources and v.by != "post_published"
                        ],
                        topic_mode,
                        posts,
                    )
                )
        return found

    async def _comments(
        self, session: AsyncSession, ids: Sequence[UUID]
    ) -> dict[UUID, SourceComment]:
        rows = await session.execute(
            select(CommentRow, PostRow.caption)
            .join(PostRow, PostRow.id == CommentRow.post_id)
            .where(CommentRow.id.in_(ids))
        )
        found = {}
        for comment, caption in rows:
            if comment.deleted_at is not None:
                found[comment.id] = _gone(comment.id, caption)
                continue
            state: Literal["visible", "hidden", "removed"] = (
                "removed"
                if comment.removed_at
                else "hidden"
                if comment.hidden_at
                else "visible"
            )
            found[comment.id] = SourceComment(
                comment.id, comment.author_handle, comment.text, state, caption
            )
        return found

    async def _latest_post(
        self, session: AsyncSession, persona_id: UUID, at: datetime
    ) -> UsedBy | None:
        post = await session.scalar(
            select(PostRow)
            .where(PostRow.persona_id == persona_id, PostRow.published_at <= at)
            .order_by(PostRow.published_at.desc())
            .limit(1)
        )
        if post is None or post.published_at is None:
            return None
        return UsedBy(post.id, post.caption, post.published_at)


def _gone(comment_id: UUID, caption: str | None = None) -> SourceComment:
    return SourceComment(comment_id, None, None, "deleted", caption)
