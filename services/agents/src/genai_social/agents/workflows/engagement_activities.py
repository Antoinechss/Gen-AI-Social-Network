"""Activities for EngagementWorkflow, bound to the worker-level PipelineDeps."""

import logging
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from temporalio import activity

from genai_social.agents.reasoning.engagement import select_candidates
from genai_social.agents.reasoning.erasure import erase_deleted_comments
from genai_social.agents.reasoning.ports import PipelineDeps
from genai_social.agents.reasoning.steps import persona_system_prompt
from genai_social.agents.schemas.engagement import (
    MAX_REPLY_LENGTH,
    ReplyBatch,
    ReplyRecord,
)
from genai_social.agents.schemas.memory import NewEvent
from genai_social.agents.workflows.common import step_failed_is_non_retryable
from genai_social.agents.workflows.models import (
    CursorInput,
    DraftRepliesInput,
    EngagementBatch,
    FetchCandidatesInput,
    PublishReplyInput,
)

logger = logging.getLogger(__name__)


class EngagementActivities:
    def __init__(self, deps: PipelineDeps) -> None:
        self._deps = deps

    def all(self) -> list[Callable[..., Awaitable[Any]]]:
        return [
            self.erase_deleted,
            self.fetch_candidates,
            self.draft_replies,
            self.publish_reply,
            self.advance_cursor,
        ]

    @activity.defn(name="engagement_erase_deleted")
    async def erase_deleted(self, persona_id: UUID) -> int:
        """Erase from the memory what people have deleted. Never fails the tick: it
        runs again at the next one."""
        story = self._deps.story
        if story is None:
            return 0
        try:
            return await erase_deleted_comments(story, self._deps.platform, persona_id)
        except Exception:
            logger.warning("couldn't erase deleted comments", exc_info=True)
            return 0

    @activity.defn(name="engagement_fetch_candidates")
    async def fetch_candidates(self, request: FetchCandidatesInput) -> EngagementBatch:
        """Human comments since the cursor, minus already-replied, ranked and capped."""
        memory, persona_id = self._deps.memory, request.persona_id
        with step_failed_is_non_retryable():
            cursor = await memory.engagement_cursor(persona_id)
            comments = await self._deps.platform.comments_since(persona_id, cursor)
            replied = await memory.replied_comment_ids(
                persona_id, tuple(c.comment_id for c in comments)
            )
            recent = await memory.replies_since(persona_id, request.window_start)
        return EngagementBatch(
            candidates=select_candidates(comments, replied, request.limit),
            newest_seen=max((c.created_at for c in comments), default=None),
            replies_last_24h=len(recent),
            recent_reply_texts=tuple(r.text for r in recent),
        )

    @activity.defn(name="engagement_draft_replies")
    async def draft_replies(self, request: DraftRepliesInput) -> ReplyBatch:
        persona = request.persona
        comments = [c.model_dump(mode="json") for c in request.candidates]
        with step_failed_is_non_retryable():
            return await self._deps.llm.generate(
                persona=persona,
                step="DraftReplies",
                tier="cheap",
                system=persona_system_prompt(persona),
                prompt=(
                    f"Humans commented on your posts. Pick at most {request.budget} worth "
                    f"answering and draft one reply each. Engagement style: "
                    f"{persona.core.engagement_style}. Replies: at most {MAX_REPLY_LENGTH} "
                    f"characters, no links, never repeat yourself.\n"
                    f"Comments (JSON): {comments}"
                ),
                output_type=ReplyBatch,
            )

    @activity.defn(name="engagement_publish_reply")
    async def publish_reply(self, request: PublishReplyInput) -> UUID:
        """Publish (idempotent per persona and comment) and record the reply in memory."""
        comment = request.comment
        with step_failed_is_non_retryable():
            reply_id = await self._deps.platform.publish_reply(
                request.persona_id,
                comment.comment_id,
                request.text,
                idempotency_key=f"{request.persona_id}:{comment.comment_id}",
            )
            await self._deps.memory.record_reply(
                request.persona_id,
                ReplyRecord(
                    reply_id=reply_id,
                    comment_id=comment.comment_id,
                    post_id=comment.post_id,
                    text=request.text,
                    replied_at=request.at,
                ),
            )
            await self._remember_reply(request, reply_id)
        return reply_id

    async def _remember_reply(self, request: PublishReplyInput, reply_id: UUID) -> None:
        """A reply is an event in the layered memory. Never fails the reply."""
        story = self._deps.story
        if story is None:
            return
        comment = request.comment
        event = NewEvent(
            kind="reply_sent",
            text=f"Replied to {comment.author_handle}: {request.text}",
            at=request.at,
            refs=(comment.post_id, comment.comment_id, reply_id),
            key=f"reply:{comment.comment_id}",
        )
        try:
            await story.add_event(request.persona_id, event)
        except Exception:
            logger.warning("couldn't remember reply %s", reply_id, exc_info=True)

    @activity.defn(name="engagement_advance_cursor")
    async def advance_cursor(self, request: CursorInput) -> None:
        with step_failed_is_non_retryable():
            await self._deps.memory.set_engagement_cursor(
                request.persona_id, request.cursor
            )
