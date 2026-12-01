"""Steps that only run for some archetypes or content modes."""

from typing import Any

from genai_social.agents.reasoning.context import (
    PipelineContext,
    Rewind,
    StepFailed,
    need,
)
from genai_social.agents.reasoning.ports import RECENT_TOPICS_WINDOW
from genai_social.agents.reasoning.steps import (
    DepsStep,
    LocalStep,
    persona_system_prompt,
)
from genai_social.agents.schemas.archetypes import (
    FICTIONAL_PERSON,
    EmbodiedModule,
    PartialModule,
)
from genai_social.agents.schemas.loop import GenerationSpec, ResearchNotes, Verdict
from genai_social.agents.schemas.persona import Persona


def _embodied(persona: Persona) -> EmbodiedModule:
    if not isinstance(persona.module, EmbodiedModule):
        raise StepFailed(
            f"step requires an embodied persona, got {persona.module.kind!r}"
        )
    return persona.module


def _partial(persona: Persona) -> PartialModule:
    if not isinstance(persona.module, PartialModule):
        raise StepFailed(
            f"step requires a partial persona, got {persona.module.kind!r}"
        )
    return persona.module


def _revalidated(spec: GenerationSpec, **updates: Any) -> GenerationSpec:
    """Copy the spec with updates and rerun its validators (model_copy skips them)."""
    return GenerationSpec.model_validate(spec.model_dump() | updates)


# --- Embodied ---


class ContinuityCheck(DepsStep):
    """Reject plans that contradict the character's backstory or past life events."""

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        module = _embodied(ctx.persona)
        plan = need(ctx.plan, "plan")
        events = await self.deps.memory.life_events(ctx.persona.core.id)
        verdict = await self.deps.llm.generate(
            persona=ctx.persona,
            step=self.name,
            tier="mid",
            system=persona_system_prompt(ctx.persona),
            prompt=(
                "Does this plan stay consistent with your character?\n"
                f"Backstory: {module.backstory}\nHome: {module.home_setting}\n"
                f"Past life events: {list(events)}\n"
                f"Plan (JSON):\n{plan.model_dump_json()}"
            ),
            output_type=Verdict,
        )
        if not verdict.passed:
            reason = "; ".join(verdict.issues)
            raise Rewind("Plan", f"continuity check failed: {reason}", ctx)
        return ctx


def identity_prompt(module: EmbodiedModule) -> str:
    """Added to every prompt that generates an embodied persona."""
    adult = "adult, " if module.art_style == "photoreal" else ""
    return (
        f"Character ({adult}{FICTIONAL_PERSON}): {module.character_description}. "
        f"Signature elements: {', '.join(module.signature_elements)}."
    )


class IdentityInjection(LocalStep):
    """Pin the character's look and voice onto the spec, whatever the LLM wrote."""

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        module = _embodied(ctx.persona)
        spec = need(ctx.spec, "spec")
        spec = _revalidated(
            spec,
            prompt=f"{spec.prompt}\n{identity_prompt(module)}",
            reference_images=module.reference_images,
            voice=module.voice.model_dump() if spec.narration_script else None,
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


# --- Partial ---


class SignatureInjection(LocalStep):
    """Pin the persona's visual signature and voice onto the spec."""

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        module = _partial(ctx.persona)
        spec = need(ctx.spec, "spec")
        spec = _revalidated(
            spec,
            prompt=f"{spec.prompt}\nVisual signature: {module.visual_signature}.",
            voice=module.voice.model_dump() if spec.narration_script else None,
        )
        return ctx.model_copy(update={"spec": spec})


# --- Faceless ---


class TopicDedup(DepsStep):
    """Replan if the topic is too similar to a recently covered one.

    Similarity comes from MemoryStore.similar_topics (pgvector cosine in Postgres);
    the threshold is PipelineDeps.topic_similarity_threshold (default 0.85).
    """

    async def run(self, ctx: PipelineContext) -> PipelineContext:
        plan = need(ctx.plan, "plan")
        matches = await self.deps.memory.similar_topics(
            ctx.persona.core.id,
            plan.topic,
            self.deps.topic_similarity_threshold,
            recent=RECENT_TOPICS_WINDOW,
        )
        if matches:
            best = matches[0]
            raise Rewind(
                "Plan",
                f"topic {plan.topic!r} was covered recently "
                f"(similar to {best.topic!r}, {best.similarity:.2f})",
                ctx,
            )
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
