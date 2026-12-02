"""The order of runs that started before workflow.patched("checks-before-media"):
critique and fact check after Generate. Delete with that branch, once no such run is
left. See test_pipeline.py for the current order."""

import logging
from functools import partial

import pytest

from genai_social.agents.reasoning.context import (
    StepFailed,
)
from genai_social.agents.reasoning.pipeline import (
    MAX_RETRIES,
    build_pipeline,
)
from genai_social.agents.schemas.loop import (
    GenerationSpec,
    PostPlan,
    ResearchNotes,
)
from genai_social.agents.schemas.persona import Persona
from tests import helpers
from tests.factories import (
    HANDLE,
    VOICE,
    embodied_module,
    partial_module,
)
from tests.fakes import FakeMemory
from tests.helpers import (
    EMBODIED,
    EMBODIED_KNOWLEDGE,
    FACELESS,
    FACELESS_KNOWLEDGE,
    PARTIAL,
    PASS,
    critique,
    fail,
    plan,
    setup,
    spec,
)

run = partial(helpers.run, checks_before_media=False)

# --- Assembly ---

HEAD = ["Observe", "Reflect", "Plan"]
TAIL = ["Generate", "Critique"]


@pytest.mark.parametrize(
    ("persona", "expected"),
    [
        (
            EMBODIED,
            [
                *HEAD,
                "ContinuityCheck",
                "BuildSpec",
                "IdentityInjection",
                *TAIL,
                "SubmitForReview",
            ],
        ),
        (PARTIAL, [*HEAD, "BuildSpec", "SignatureInjection", *TAIL, "SubmitForReview"]),
        (FACELESS, [*HEAD, "TopicDedup", "BuildSpec", *TAIL, "SubmitForReview"]),
        (
            FACELESS_KNOWLEDGE,
            [
                *HEAD,
                "TopicDedup",
                "KnowledgeResearch",
                "BuildSpec",
                *TAIL,
                "FactCheckGate",
                "SubmitForReview",
            ],
        ),
        (
            EMBODIED_KNOWLEDGE,
            [
                *HEAD,
                "ContinuityCheck",
                "KnowledgeResearch",
                "BuildSpec",
                "IdentityInjection",
                *TAIL,
                "FactCheckGate",
                "SubmitForReview",
            ],
        ),
    ],
    ids=["embodied", "partial", "faceless", "faceless-knowledge", "embodied-knowledge"],
)
def test_build_pipeline(persona: Persona, expected: list[str]) -> None:
    steps = build_pipeline(persona, setup(persona).deps, checks_before_media=False)
    assert [type(step).__name__ for step in steps] == expected


# --- Happy paths ---


@pytest.mark.parametrize(
    "persona", [EMBODIED, PARTIAL, FACELESS, FACELESS_KNOWLEDGE, EMBODIED_KNOWLEDGE]
)
def test_submits_pending_review_request(persona: Persona) -> None:
    fakes = setup(persona)
    result = run(persona, fakes)

    assert result.status == "submitted"
    assert result.context.retries == 0
    [request] = fakes.platform.submitted
    assert request.status == "pending_review"
    assert request.persona_id == persona.core.id
    assert request.caption == plan().caption_draft
    assert request.media_uri == "fake://media/1.mp4"
    assert request.request_id is not None


def test_each_submission_gets_its_own_request_id() -> None:
    fakes = setup(FACELESS)
    run(FACELESS, fakes)
    run(FACELESS, fakes)

    first, second = fakes.platform.submitted
    assert first.request_id is not None and second.request_id is not None
    assert first.request_id != second.request_id


def test_embodied_identity_injected_and_no_life_event_before_approval() -> None:
    fakes = setup(EMBODIED)
    run(EMBODIED, fakes)

    [generated] = fakes.media.specs
    module = embodied_module()
    assert generated.reference_images == tuple(module["reference_images"])
    assert generated.voice is not None and generated.voice.voice_id == VOICE["voice_id"]
    assert module["character_description"] in generated.prompt
    assert fakes.memory.events == []  # logged by on_post_approved, not the pipeline


def test_partial_signature_injected() -> None:
    fakes = setup(PARTIAL)
    run(PARTIAL, fakes)

    [generated] = fakes.media.specs
    assert partial_module()["visual_signature"] in generated.prompt
    assert generated.voice is not None and generated.voice.voice_id == VOICE["voice_id"]


# --- Retry paths ---


def test_regenerate_reruns_generate_only() -> None:
    fakes = setup(FACELESS, critique("regenerate"), critique("publish"))
    result = run(FACELESS, fakes)

    assert result.status == "submitted"
    assert result.context.retries == 1
    assert len(fakes.media.specs) == 2
    assert fakes.llm.count(PostPlan) == 1
    assert fakes.llm.count(GenerationSpec) == 1
    assert fakes.platform.submitted[0].media_uri == "fake://media/2.mp4"


def test_replan_reruns_from_plan_with_feedback() -> None:
    fakes = setup(FACELESS, critique("replan"), critique("publish"))
    result = run(FACELESS, fakes)

    assert result.status == "submitted"
    assert result.context.retries == 1
    assert fakes.llm.count(PostPlan) == 2
    assert fakes.llm.count(GenerationSpec) == 2
    assert result.context.feedback == ("critique asked to replan: needs replan",)
    second_plan_prompt = fakes.llm.prompts(PostPlan)[1]
    assert "needs replan" in second_plan_prompt


def test_drop_after_max_retries(caplog: pytest.LogCaptureFixture) -> None:
    fakes = setup(
        FACELESS, critique("regenerate"), critique("replan"), critique("regenerate")
    )
    with caplog.at_level(logging.WARNING):
        result = run(FACELESS, fakes)

    assert result.status == "dropped"
    assert result.context.retries == MAX_RETRIES
    assert result.reason is not None and "max retries (2) reached" in result.reason
    assert len(fakes.media.specs) == MAX_RETRIES + 1
    assert fakes.platform.submitted == []
    assert f"@{HANDLE} post dropped" in caplog.text


def test_critique_drop_stops_immediately(caplog: pytest.LogCaptureFixture) -> None:
    fakes = setup(FACELESS, critique("drop"))
    with caplog.at_level(logging.WARNING):
        result = run(FACELESS, fakes)

    assert result.status == "dropped"
    assert result.context.retries == 0
    assert fakes.platform.submitted == []
    assert "critique dropped the post" in caplog.text


def test_gates_and_critique_share_the_retry_budget() -> None:
    memory = FakeMemory(topics=["meal prep"])  # every plan is a duplicate
    fakes = setup(FACELESS, memory=memory)
    result = run(FACELESS, fakes)

    assert result.status == "dropped"
    assert fakes.llm.count(PostPlan) == MAX_RETRIES + 1
    assert fakes.media.specs == []


# --- Archetype gates ---


def test_topic_dedup_replans_duplicate_topic() -> None:
    fakes = setup(
        FACELESS, plan("meal prep"), plan("air fryer"), memory=FakeMemory(["meal prep"])
    )
    result = run(FACELESS, fakes)

    assert result.status == "submitted"
    assert result.context.retries == 1
    assert fakes.platform.submitted[0].plan.topic == "air fryer"


def test_continuity_failure_replans() -> None:
    fakes = setup(EMBODIED, fail("character never owned a car"), PASS)
    result = run(EMBODIED, fakes)

    assert result.status == "submitted"
    assert result.context.retries == 1
    assert fakes.llm.count(PostPlan) == 2


def test_fact_check_failure_replans() -> None:
    fakes = setup(FACELESS_KNOWLEDGE, fail("protein figure unsupported"), PASS)
    result = run(FACELESS_KNOWLEDGE, fakes)

    assert result.status == "submitted"
    assert result.context.retries == 1
    assert fakes.llm.count(ResearchNotes) == 2
    assert "fact check failed: protein figure unsupported" in result.context.feedback


# --- BuildSpec validation ---


def test_build_spec_fails_on_reference_images_for_non_embodied() -> None:
    images = (f"assets/personas/{HANDLE}/front.png",)
    fakes = setup(FACELESS, spec(reference_images=images))

    with pytest.raises(StepFailed, match="aren.t allowed for a .faceless. persona"):
        run(FACELESS, fakes)
    assert fakes.media.specs == []


def test_build_spec_fails_on_unregistered_reference_image() -> None:
    images = (f"assets/personas/{HANDLE}/not_registered.png",)
    fakes = setup(EMBODIED, spec(reference_images=images))

    with pytest.raises(StepFailed, match="not among the persona's references"):
        run(EMBODIED, fakes)


def test_build_spec_fails_on_media_type_mismatch() -> None:
    fakes = setup(
        FACELESS,
        spec(media_type="image", duration_s=None, voice=None, narration_script=None),
    )

    with pytest.raises(StepFailed, match="does not match plan format"):
        run(FACELESS, fakes)
