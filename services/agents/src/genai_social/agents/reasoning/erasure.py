"""A person's own deletion, or a moderator's removal (#101), reaches the layered memory
(ADR 0019, 0023).

The platform keeps a tombstone for a deleted comment, and removes it once nothing replies
to it; deleting an account deletes the person's comments. The memory copies words from
comments (events, signals), so the agents sweep it: every post or comment id that the
memory refers to and that is a deleted comment now gets erased from the memory.
"""

from uuid import UUID

from genai_social.agents.reasoning.ports import MemoryStore, PlatformClient, StoryStore

ERASURE_ACTOR = "platform"
ERASURE_REASON = "the comment was deleted, or removed by a moderator"


async def erase_deleted_comments(
    story: StoryStore,
    platform: PlatformClient,
    persona_id: UUID,
    memory: MemoryStore | None = None,
) -> int:
    """Erase what the memory copied from comments that a person has deleted (the layered
    memory, and the stored daily reflections made from them). Returns how many items
    were erased. Idempotent: erased items no longer refer to anything."""
    known = await story.commented_ids(persona_id)
    if memory is not None:
        known = tuple(
            dict.fromkeys((*known, *await memory.reflection_comment_ids(persona_id)))
        )
    gone = await platform.erased_ids(known)
    if not gone:
        return 0
    erased = await story.erase_comments(
        persona_id, sorted(gone), ERASURE_ACTOR, ERASURE_REASON
    )
    if memory is not None:
        erased += await memory.erase_reflections(persona_id, sorted(gone))
    return erased
