"""EngagementWorkflow: one tick of replying to human comments. Replies auto-publish."""

from datetime import datetime, timedelta
from uuid import UUID

from temporalio import workflow
from temporalio.exceptions import ActivityError

with workflow.unsafe.imports_passed_through():
    from genai_social.agents.reasoning.engagement import check_drafts, reply_budget
    from genai_social.agents.schemas.loop import EngagementConfig
    from genai_social.agents.schemas.persona import Persona
    from genai_social.agents.workflows.activities import PostingActivities
    from genai_social.agents.workflows.common import call, skipped_for_budget
    from genai_social.agents.workflows.engagement_activities import EngagementActivities
    from genai_social.agents.workflows.models import (
        CursorInput,
        DraftBanterInput,
        DraftPostRepliesInput,
        DraftRepliesInput,
        DroppedReplyInfo,
        EngagementResult,
        FetchBatchesInput,
        FetchCandidatesInput,
        FlagCommentInput,
        MarkPassedInput,
        PlanBanterInput,
        PublishBanterInput,
        PublishReplyInput,
    )

DAILY_WINDOW = timedelta(hours=24)
BANTER_PATCH = "agent-banter"
"""workflow.patched() id: before it, agents never commented on each other (ADR 0021)."""
REPLY_V2_PATCH = "reply-loop-v2"
"""workflow.patched() id: before it, one call per tick for all posts, and a cursor that
left unanswered comments behind."""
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
        if workflow.patched(REPLY_V2_PATCH):
            return await self._run_v2(persona_id, persona, config, now)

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

    async def _run_v2(
        self,
        persona_id: UUID,
        persona: Persona,
        config: EngagementConfig,
        now: datetime,
    ) -> EngagementResult:
        """One tick: the unanswered comments of the last days, one model call per post."""
        handle = persona.core.handle
        plan = await call(
            EngagementActivities.fetch_batches,
            FetchBatchesInput(persona_id=persona_id, config=config, now=now),
        )
        recent = list(plan.recent_reply_texts)
        replied_to: list[UUID] = []
        dropped: list[DroppedReplyInfo] = []
        skipped: str | None = None
        calls_left = plan.calls_left
        for batch in plan.batches:
            if calls_left <= 0:  # checked before each call; the ledger counts the rest
                skipped = (
                    f"reply call cap reached ({config.max_reply_calls_per_day}/day)"
                )
                workflow.logger.warning("@%s replies skipped: %s", handle, skipped)
                break
            calls_left -= 1
            try:
                drafts = await call(
                    EngagementActivities.draft_post_replies,
                    DraftPostRepliesInput(
                        persona=persona,
                        batch=batch,
                        regulars=tuple(
                            r
                            for r in plan.regulars
                            if r.username.casefold()
                            in {c.author_handle.casefold() for c in batch.comments}
                        ),
                    ),
                )
            except ActivityError as exc:
                if (reason := skipped_for_budget(exc)) is None:
                    raise
                workflow.logger.warning("@%s replies skipped: %s", handle, reason)
                skipped = reason  # what is left is read again at a later tick
                break
            comments = {c.comment_id: c for c in batch.comments}
            flagged = {
                f.comment_id for f in drafts.moderation if f.comment_id in comments
            }
            for flag in drafts.moderation:
                if flag.comment_id in comments:
                    await call(
                        EngagementActivities.flag_comment,
                        FlagCommentInput(
                            persona_id=persona_id,
                            comment=comments[flag.comment_id],
                            reason=flag.reason,
                            at=now,
                        ),
                    )
            accepted, rejected = check_drafts(
                [d for d in drafts.replies if d.comment_id not in flagged],
                batch.comments,
                recent,
                batch.budget,
                stay_in_character=True,
            )
            for drop in rejected:  # dropped and logged, never retried
                workflow.logger.info(
                    "@%s dropped reply to %s: %s", handle, drop.comment_id, drop.reason
                )
                dropped.append(
                    DroppedReplyInfo(comment_id=drop.comment_id, reason=drop.reason)
                )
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
                recent.append(draft.text)
            # Offered and not answered (the model's choice, or a failed check): passed.
            answered = {d.comment_id for d in accepted}
            passed = tuple(
                c
                for c in batch.comments
                if c.comment_id not in answered and c.comment_id not in flagged
            )
            if passed:
                await call(
                    EngagementActivities.mark_passed,
                    MarkPassedInput(persona_id=persona_id, comments=passed, at=now),
                )
        if workflow.patched(BANTER_PATCH):
            try:  # optional: never fails the tick after the replies went out
                await self._banter(persona, config, now)
            except ActivityError:
                workflow.logger.warning("@%s banter failed", handle, exc_info=True)
        return EngagementResult(
            read=sum(len(b.comments) for b in plan.batches),
            budget=plan.budget,
            replied_to=tuple(replied_to),
            dropped=tuple(dropped),
            skipped=skipped,
        )

    async def _banter(
        self, persona: Persona, config: EngagementConfig, now: datetime
    ) -> None:
        """At most one comment on another agent (or reply to one) per tick, published
        without review (ADR 0021). Over a cap or out of budget, it waits."""
        handle = persona.core.handle
        plan = await call(
            EngagementActivities.plan_banter,
            PlanBanterInput(persona=persona, config=config, now=now),
        )
        if plan is None:
            return
        try:
            draft = await call(
                EngagementActivities.draft_banter,
                DraftBanterInput(persona=persona, plan=plan),
            )
        except ActivityError as exc:
            if (reason := skipped_for_budget(exc)) is None:
                raise
            workflow.logger.warning("@%s banter skipped: %s", handle, reason)
            return
        await call(
            EngagementActivities.publish_banter,
            PublishBanterInput(persona=persona, plan=plan, draft=draft, at=now),
        )
