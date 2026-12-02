"""EngagementWorkflow: one tick of replying to human comments. Replies auto-publish."""

from datetime import timedelta
from uuid import UUID

from temporalio import workflow
from temporalio.exceptions import ActivityError

with workflow.unsafe.imports_passed_through():
    from genai_social.agents.reasoning.engagement import check_drafts, reply_budget
    from genai_social.agents.schemas.loop import EngagementConfig
    from genai_social.agents.workflows.activities import PostingActivities
    from genai_social.agents.workflows.common import call, skipped_for_budget
    from genai_social.agents.workflows.engagement_activities import EngagementActivities
    from genai_social.agents.workflows.models import (
        CursorInput,
        DraftRepliesInput,
        DroppedReplyInfo,
        EngagementResult,
        FetchCandidatesInput,
        PublishReplyInput,
    )

DAILY_WINDOW = timedelta(hours=24)
ERASE_PATCH = "erase-deleted-comments"
"""workflow.patched() id: before it, a tick didn't erase what people had deleted."""


@workflow.defn
class EngagementWorkflow:
    @workflow.run
    async def run(
        self, persona_id: UUID, config: EngagementConfig | None = None
    ) -> EngagementResult:
        config = config or EngagementConfig()
        now = workflow.now()
        persona = await call(PostingActivities.load_persona, persona_id)
        handle = persona.core.handle
        if workflow.patched(ERASE_PATCH):
            await call(EngagementActivities.erase_deleted, persona_id)

        batch = await call(
            EngagementActivities.fetch_candidates,
            FetchCandidatesInput(
                persona_id=persona_id,
                limit=config.max_comments_read,
                window_start=now - DAILY_WINDOW,
            ),
        )
        budget = reply_budget(config, batch.replies_last_24h)
        replied_to: list[UUID] = []
        dropped: list[DroppedReplyInfo] = []

        if budget == 0:
            workflow.logger.info(
                "@%s reply cap reached, not replying this tick", handle
            )
        elif batch.candidates:
            try:
                drafts = await call(
                    EngagementActivities.draft_replies,
                    DraftRepliesInput(
                        persona=persona, candidates=batch.candidates, budget=budget
                    ),
                )
            except ActivityError as exc:
                if (reason := skipped_for_budget(exc)) is None:
                    raise
                workflow.logger.warning("@%s replies skipped: %s", handle, reason)
                # The cursor stays put, so a later tick can still answer these.
                return EngagementResult(
                    read=len(batch.candidates), budget=budget, skipped=reason
                )
            accepted, rejected = check_drafts(
                drafts.replies, batch.candidates, batch.recent_reply_texts, budget
            )
            for drop in rejected:  # dropped and logged, never retried
                workflow.logger.info(
                    "@%s dropped reply to %s: %s", handle, drop.comment_id, drop.reason
                )
                dropped.append(
                    DroppedReplyInfo(comment_id=drop.comment_id, reason=drop.reason)
                )

            comments = {c.comment_id: c for c in batch.candidates}
            for draft in accepted:
                await call(
                    EngagementActivities.publish_reply,
                    PublishReplyInput(
                        persona_id=persona_id,
                        comment=comments[draft.comment_id],
                        text=draft.text,
                        at=now,
                    ),
                )
                replied_to.append(draft.comment_id)

        # Advance past everything fetched, replied to or not: comments outside the
        # top `max_comments_read` or over the cap are deliberately left unanswered.
        if batch.newest_seen is not None:
            await call(
                EngagementActivities.advance_cursor,
                CursorInput(persona_id=persona_id, cursor=batch.newest_seen),
            )
        return EngagementResult(
            read=len(batch.candidates),
            budget=budget,
            replied_to=tuple(replied_to),
            dropped=tuple(dropped),
            cursor=batch.newest_seen,
        )
