"""The character's own steps, and those that only run for some content modes."""

import logging
from typing import Any

from genai_social.agents.reasoning.added_prompt import identity_prompt
from genai_social.agents.reasoning.canon import KINDS_RULE
from genai_social.agents.reasoning.context import (
    PipelineContext,
    Rewind,
    need,
)
from genai_social.agents.reasoning.ports import RECENT_TOPICS_WINDOW
from genai_social.agents.reasoning.steps import (
    DepsStep,
    LocalStep,
    persona_system_prompt,
    record_failure,
)
from genai_social.agents.schemas.loop import (
    ContinuityVerdict,
    GenerationSpec,
    ResearchNotes,
    Verdict,
)
from genai_social.agents.voice_words import lively

logger = logging.getLogger(__name__)


def _revalidated(spec: GenerationSpec, **updates: Any) -> GenerationSpec:
    """Copy the spec with updates and rerun its validators (model_copy skips them)."""
    return GenerationSpec.model_validate(spec.model_dump() | updates)


# --- The character ---


class ContinuityCheck(DepsStep):
    """Reject plans that contradict what the character's canon says (backstory, home, past life
    events, earlier posts). Nothing else blocks: not the time of day a post shows (it may be
    about last night), not its style, a missing question or how it is worded."""

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        module = ctx.persona.module
        plan = need(ctx.plan, "plan")
        events = await self.deps.memory.life_events(ctx.persona.core.id)
        earlier = (
            [p.topic for p in ctx.observation.recent_posts] if ctx.observation else []
        )
        home = ctx.persona.core.location
        verdict = await self.deps.llm.generate(
            persona=ctx.persona,
            step=self.name,
            tier="mid",
            system=persona_system_prompt(ctx.persona),
            prompt=(
                "Check this plan for CONTRADICTIONS with your canon: a fact in the plan (who "
                "you are, where you live, what happened to you, what you own or did) that "
                "cannot be true given what the canon below says. Give each with the canon "
                "fact it conflicts with, quoted. Something the canon says nothing about (a new "
                "place, person or event) is NOT a contradiction. When the post goes out and "
                "what time of day it shows (it may be about last night or any earlier "
                "moment), whether it asks a question, its style or tone and how it is worded "
                f"are never contradictions: at most warnings. {KINDS_RULE}\n"
                f"Backstory: {module.backstory}\n"
                f"Home: {f'{home.city}, {home.country}. ' if home else ''}{module.home_setting}\n"
                f"Past life events: {list(events)}\n"
                f"Your earlier posts: {earlier}\n"
                f"Plan (JSON):\n{plan.model_dump_json(exclude={'rationale', 'looking_back'})}"
            ),
            output_type=ContinuityVerdict,
        )
        if verdict.warnings:
            logger.info(
                "@%s continuity warnings: %s",
                ctx.persona.core.handle,
                "; ".join(verdict.warnings)[:300],
            )
        if found := verdict.blocking:
            reason = "; ".join(
                f"{c.claim} (conflicts with: {c.conflicts_with})" for c in found
            )
            await record_failure(
                self.deps, ctx.persona.core.id, "continuity_check", reason, model="mid"
            )
            raise Rewind("Plan", f"continuity check failed: {reason}", ctx)
        return ctx


class IdentityInjection(LocalStep):
    """Pin the character's look and voice onto the spec, whatever the LLM wrote."""

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        module = ctx.persona.module
        spec = need(ctx.spec, "spec")
        # Only an image the character is in gets their look: a scene, object or view
        # is made without it, and without their photos (ADR 0032).
        left = ctx.plan.leave_out if ctx.plan else ()
        look = identity_prompt(module, left)
        spec = _revalidated(
            spec,
            prompt=f"{spec.prompt}\n{look}" if spec.shows_person else spec.prompt,
            more_slides=tuple(
                s.model_dump()
                | ({"prompt": f"{s.prompt}\n{look}"} if s.shows_person else {})
                for s in spec.more_slides
            ),
            reference_images=module.reference_images,
            voice=lively(module.voice).model_dump() if spec.narration_script else None,
            leave_out=left,
        )
        return ctx.model_copy(update={"spec": spec})


class LogLifeEvent(DepsStep):
    """Record the post as something that happened in the character's life.

    Not part of the posting pipeline: runs from hooks.on_post_approved. Keyed on
    the post's request_id (from ctx.publish_request), so a retried hook logs once.
    """

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        plan = need(ctx.plan, "plan")
        request = ctx.publish_request
        await self.deps.memory.log_life_event(
            ctx.persona.core.id,
            f"Posted about {plan.topic}: {plan.angle}",
            request_id=request.request_id if request else None,
        )
        return ctx


# --- Repetition ---


class TopicDedup(DepsStep):
    """Replan if the topic is too similar to a recently covered one.

    Similarity comes from MemoryStore.similar_topics (pgvector cosine in Postgres);
    the threshold is PipelineDeps.topic_similarity_threshold (default
    0.82, ADR 0026).
    """

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        plan = need(ctx.plan, "plan")
        if self.deps.nudge_mode == "always" and ctx.nudges:
            return ctx  # the owner asked for it, even if it was covered (ADR 0050)
        if plan.plays_turn or plan.answers:
            return ctx  # it comes back to something on purpose (ADR 0063)
        matches = await self.deps.memory.similar_topics(
            ctx.persona.core.id,
            plan.topic,
            self.deps.topic_similarity_threshold,
            recent=RECENT_TOPICS_WINDOW,
        )
        if matches:
            best = matches[0]
            reason = (
                f"topic {plan.topic!r} was covered recently "
                f"(similar to {best.topic!r}, {best.similarity:.2f})"
            )
            await record_failure(
                self.deps, ctx.persona.core.id, "repetition_check", reason
            )
            raise Rewind("Plan", reason, ctx)
        return ctx


# --- Knowledge content mode ---


class KnowledgeResearch(DepsStep):
    """Only for runs that started before CHECKS_BEFORE_MEDIA: its notes come from the
    model's memory, not from real pages. See GroundedResearch."""

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        knowledge = need(ctx.persona.knowledge, "persona.knowledge")
        plan = need(ctx.plan, "plan")
        research = await self.deps.llm.generate(
            persona=ctx.persona,
            step=self.name,
            tier="frontier",
            system=persona_system_prompt(ctx.persona),
            prompt=(
                f"Research facts for a post on {plan.topic!r} ({plan.angle}). "
                f"Only use these sources: {list(knowledge.knowledge_sources)}."
            ),
            output_type=ResearchNotes,
        )
        return ctx.model_copy(update={"research": research})


class FactCheckGate(DepsStep):
    """Only for runs that started before CHECKS_BEFORE_MEDIA; see FactCheck."""

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        plan = need(ctx.plan, "plan")
        spec = need(ctx.spec, "spec")
        research = need(ctx.research, "research")
        verdict = await self.deps.llm.generate(
            persona=ctx.persona,
            step=self.name,
            tier="frontier",
            system="You are a strict fact checker. Flag any claim not backed by the notes.",
            prompt=(
                f"Research notes (JSON):\n{research.model_dump_json()}\n"
                f"Caption: {plan.caption_draft}\n"
                f"Narration: {spec.narration_script or '(none)'}"
            ),
            output_type=Verdict,
        )
        if not verdict.passed:
            reason = "; ".join(verdict.issues)
            raise Rewind("Plan", f"fact check failed: {reason}", ctx)
        return ctx
