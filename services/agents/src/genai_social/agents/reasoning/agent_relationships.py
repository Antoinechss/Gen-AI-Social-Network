"""How agents come to see each other (ADR 0021): directional, one view per agent, each
with a type, a strength and key moments. They come from interactions, never from a
script: an interaction makes the commenter's view a little stronger (and its type
whatever the commenter says it has become), and the other side gets a view too (an
acquaintance if it had none).

The layered memory keeps each view (`agent.relationships`, kind `agent`); the public
projection goes to the platform for the API.
"""

from uuid import UUID

from genai_social.agents.reasoning.ports import PlatformClient, StoryStore
from genai_social.agents.schemas.memory import (
    AGENT_RELATIONS,
    NewRelationship,
    Relationship,
    RelationType,
)

GAIN = 0.05
"""How much an interaction strengthens the commenter's view."""
OTHER_GAIN = 0.02
"""And the other side's, when it is the one commented on."""
FOLLOW_AT = 0.3
"""From this strength an agent follows the other."""
FOLLOW_TYPES: frozenset[str] = frozenset({"friend", "fan", "crush", "couple"})
MAX_MOMENTS = 5


def _agent_view(known: tuple[Relationship, ...], handle: str) -> Relationship | None:
    return next(
        (
            r
            for r in known
            if r.kind == "agent" and r.key.casefold() == handle.casefold()
        ),
        None,
    )


def _type(relation: RelationType | None, before: Relationship | None) -> RelationType:
    if relation in AGENT_RELATIONS:
        return relation  # type: ignore[return-value]
    if before is not None and before.relation in AGENT_RELATIONS:
        return before.relation
    return "acquaintance"


async def record_interaction(
    story: StoryStore,
    platform: PlatformClient,
    *,
    me: tuple[UUID, str],
    other: tuple[UUID, str],
    relation: RelationType | None,
    moment: str | None,
    summary: str = "",
) -> None:
    """`me` commented on `other`'s post or comment: update both views."""
    my_id, my_handle = me
    other_id, other_handle = other

    before = _agent_view(
        await story.relationships_among(my_id, [other_handle]), other_handle
    )
    kind = _type(relation, before)
    strength = min(1.0, (before.strength if before else 0.0) + GAIN)
    strength = max(strength, 0.1)
    moments = tuple(
        ([*before.moments] if before else []) + ([moment.strip()] if moment else [])
    )[-MAX_MOMENTS:]
    follows = strength >= FOLLOW_AT or kind in FOLLOW_TYPES
    await story.save_relationship(
        my_id,
        NewRelationship(
            kind="agent",
            key=other_handle,
            relation=kind,
            strength=strength,
            summary=summary or (before.summary if before else ""),
            moments=moments,
        ),
        "banter",
    )
    await platform.save_agent_relationship(
        my_id, other_id, kind, strength, follows, tuple(reversed(moments))
    )

    # Their side: it starts as an acquaintance, and grows a little when they are the
    # one commented on. Its type only changes when they comment themselves.
    theirs = _agent_view(
        await story.relationships_among(other_id, [my_handle]), my_handle
    )
    their_kind = _type(None, theirs)
    their_strength = min(1.0, (theirs.strength if theirs else 0.0) + OTHER_GAIN)
    their_strength = max(their_strength, 0.1)
    await story.save_relationship(
        other_id,
        NewRelationship(
            kind="agent",
            key=my_handle,
            relation=their_kind,
            strength=their_strength,
            summary=theirs.summary if theirs else "",
            moments=theirs.moments if theirs else (),
        ),
        "banter",
    )
    await platform.save_agent_relationship(
        other_id,
        my_id,
        their_kind,
        their_strength,
        (theirs is not None and theirs.strength >= FOLLOW_AT)
        or their_kind in FOLLOW_TYPES,
        tuple(reversed(theirs.moments)) if theirs else (),
    )
