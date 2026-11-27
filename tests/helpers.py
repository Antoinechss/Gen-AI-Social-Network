"""Shared builders for pipeline, hook and workflow tests."""

import asyncio
from datetime import UTC, datetime
from typing import Any

from genai_social.agents.reasoning.context import (
    PipelineContext,
    PipelineResult,
)
from genai_social.agents.reasoning.pipeline import (
    build_pipeline,
    run_pipeline,
)
from genai_social.agents.schemas.loop import (
    CritiqueResult,
    Fact,
    GenerationSpec,
    Observation,
    PostPlan,
    Reflection,
    ResearchNotes,
    Verdict,
)
from genai_social.agents.schemas.persona import Persona
from tests.factories import (
    KNOWLEDGE,
    VOICE,
    embodied_module,
    faceless_module,
    make_persona,
    partial_module,
)
from tests.fakes import FakeDeps, FakeLLM, FakeMedia, FakeMemory

SCORES = {"quality": 0.8, "persona_fit": 0.9, "plan_adherence": 0.8}

OBSERVATION = Observation(
    recent_posts=(),
    top_comments=(),
    trending_topics=("air fryer",),
    observed_at=datetime(2026, 11, 27, tzinfo=UTC),
)
REFLECTION = Reflection(insights=("budget angles perform best",))
RESEARCH = ResearchNotes(
    facts=(Fact(claim="Lentils have ~9g protein per 100g", source="usda_fooddata"),)
)
PASS = Verdict(passed=True)


def plan(topic: str = "meal prep") -> PostPlan:
    return PostPlan(
        format="video",
        topic=topic,
        angle="five lunches under 20 euros",
        hook="A week of lunches for less than one takeaway.",
        caption_draft="Five lunches, one hour, under 20 euros.",
        hashtags=("#mealprep",),
        rationale="Budget content performed best.",
    )


def spec(**overrides: Any) -> GenerationSpec:
    data: dict[str, Any] = {
        "media_type": "video",
        "prompt": "top-down shot of lunch boxes being filled",
        "duration_s": 15,
        "voice": {**VOICE, "voice_id": "llm-picked-voice"},
        "narration_script": "Here's a week of lunches.",
    }
    return GenerationSpec.model_validate(data | overrides)


def critique(action: str) -> CritiqueResult:
    passed = action == "publish"
    issues = () if passed else (f"needs {action}",)
    return CritiqueResult.model_validate(
        {"passed": passed, "scores": SCORES, "issues": issues, "action": action}
    )


def fail(issue: str) -> Verdict:
    return Verdict(passed=False, issues=(issue,))


def setup(
    persona: Persona,
    *responses: Any,
    memory: FakeMemory | None = None,
    media: FakeMedia | None = None,
) -> FakeDeps:
    """Fakes with a passing default script; `responses` override per output type."""
    llm = FakeLLM([REFLECTION, plan(), spec(), critique("publish"), RESEARCH, PASS])
    llm.script(*responses)
    return FakeDeps(llm, OBSERVATION, memory or FakeMemory(), persona, media)


def run(persona: Persona, fakes: FakeDeps) -> PipelineResult:
    steps = build_pipeline(persona, fakes.deps)
    return asyncio.run(run_pipeline(steps, PipelineContext(persona=persona)))


EMBODIED = make_persona(embodied_module())
PARTIAL = make_persona(partial_module(), content_mode="creative")
FACELESS = make_persona(faceless_module())
FACELESS_KNOWLEDGE = make_persona(
    faceless_module(), content_mode="knowledge", knowledge=KNOWLEDGE
)
EMBODIED_KNOWLEDGE = make_persona(
    embodied_module(), content_mode="knowledge", knowledge=KNOWLEDGE
)
