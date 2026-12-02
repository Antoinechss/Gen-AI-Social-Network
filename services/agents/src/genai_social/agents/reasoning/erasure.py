"""A person's own deletion reaches the layered memory (ADR 0019).

The platform keeps a tombstone for a deleted comment, and removes it once nothing replies
to it; deleting an account deletes the person's comments. The memory copies words from
comments (events, signals), so the agents sweep it: every post or comment id that the
memory refers to and that is a deleted comment now gets erased from the memory.
"""

from uuid import UUID

from genai_social.agents.reasoning.ports import PlatformClient, StoryStore

ERASURE_ACTOR = "platform"
ERASURE_REASON = "a person deleted the comment or their account"


async def erase_deleted_comments(
    story: StoryStore, platform: PlatformClient, persona_id: UUID
) -> int:
    """Erase what the memory copied from comments that a person has deleted. Returns
    how many items were erased. Idempotent: erased items no longer refer to anything."""
    gone = await platform.erased_ids(await story.commented_ids(persona_id))
    if not gone:
        return 0
    return await story.erase_comments(
        persona_id, sorted(gone), ERASURE_ACTOR, ERASURE_REASON
    )
