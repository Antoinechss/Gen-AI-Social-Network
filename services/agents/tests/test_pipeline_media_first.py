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
    ContinuityVerdict,
    GenerationSpec,
    PostPlan,
    ResearchNotes,
)
from genai_social.agents.schemas.persona import Persona
from tests import helpers
from tests.factories import (
    HANDLE,
)
from tests.helpers import (
    EMBODIED,
    EMBODIED_KNOWLEDGE,
    OTHER_CHARACTER,
    OTHER_KNOWLEDGE,
    PASS,
    THIRD_CHARACTER,
    contradiction,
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
    ids=["character", "knowledge"],
)
def test_build_pipeline(persona: Persona, expected: list[str]) -> None:
    steps = build_pipeline(persona, setup(persona).deps, checks_before_media=False)
    assert [type(step).__name__ for step in steps] == expected


# --- Happy paths ---


@pytest.mark.parametrize(
    "persona",
    [EMBODIED, THIRD_CHARACTER, OTHER_CHARACTER, OTHER_KNOWLEDGE, EMBODIED_KNOWLEDGE],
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
    fakes = setup(OTHER_CHARACTER)
    run(OTHER_CHARACTER, fakes)
    run(OTHER_CHARACTER, fakes)

    first, second = fakes.platform.submitted
    assert first.request_id is not None and second.request_id is not None
    assert first.request_id != second.request_id


# --- Retry paths ---


def test_regenerate_reruns_generate_only() -> None:
    fakes = setup(OTHER_CHARACTER, critique("regenerate"), critique("publish"))
    result = run(OTHER_CHARACTER, fakes)

    assert result.status == "submitted"
    assert result.context.retries == 1
    assert len(fakes.media.specs) == 2
    assert fakes.llm.count(PostPlan) == 1
    assert fakes.llm.count(GenerationSpec) == 1
    assert fakes.platform.submitted[0].media_uri == "fake://media/2.mp4"


def test_replan_reruns_from_plan_with_feedback() -> None:
    fakes = setup(OTHER_CHARACTER, critique("replan"), critique("publish"))
    result = run(OTHER_CHARACTER, fakes)

    assert result.status == "submitted"
    assert result.context.retries == 1
    assert fakes.llm.count(PostPlan) == 2
    assert fakes.llm.count(GenerationSpec) == 2
    assert result.context.feedback == ("critique asked to replan: needs replan",)
    second_plan_prompt = fakes.llm.prompts(PostPlan)[1]
    assert "needs replan" in second_plan_prompt


def test_drop_after_max_retries(caplog: pytest.LogCaptureFixture) -> None:
    fakes = setup(
        OTHER_CHARACTER,
        critique("regenerate"),
        critique("replan"),
        critique("regenerate"),
    )
    with caplog.at_level(logging.WARNING):
        result = run(OTHER_CHARACTER, fakes)

    assert result.status == "dropped"
    assert result.context.retries == MAX_RETRIES
    assert result.reason is not None and "max retries (2) reached" in result.reason
    assert len(fakes.media.specs) == MAX_RETRIES + 1
    assert fakes.platform.submitted == []
    assert f"@{HANDLE} post dropped" in caplog.text


def test_critique_drop_stops_immediately(caplog: pytest.LogCaptureFixture) -> None:
    fakes = setup(OTHER_CHARACTER, critique("drop"))
    with caplog.at_level(logging.WARNING):
        result = run(OTHER_CHARACTER, fakes)

    assert result.status == "dropped"
    assert result.context.retries == 0
    assert fakes.platform.submitted == []
    assert "critique dropped the post" in caplog.text


def test_gates_and_critique_share_the_retry_budget() -> None:
    fakes = setup(
        OTHER_CHARACTER, contradiction("never owned a car")
    )  # every plan fails
    result = run(OTHER_CHARACTER, fakes)

    assert result.status == "dropped"
    assert fakes.llm.count(PostPlan) == MAX_RETRIES + 1
    assert fakes.media.specs == []


def test_continuity_failure_replans() -> None:
    fakes = setup(
        EMBODIED, contradiction("character never owned a car"), ContinuityVerdict()
    )
    result = run(EMBODIED, fakes)

    assert result.status == "submitted"
    assert result.context.retries == 1
    assert fakes.llm.count(PostPlan) == 2


def test_fact_check_failure_replans() -> None:
    # The verdicts: continuity, then the fact check gate.
    fakes = setup(OTHER_KNOWLEDGE, fail("protein figure unsupported"), PASS)
    result = run(OTHER_KNOWLEDGE, fakes)

    assert result.status == "submitted"
    assert result.context.retries == 1
    assert fakes.llm.count(ResearchNotes) == 2
    assert "fact check failed: protein figure unsupported" in result.context.feedback


# --- BuildSpec validation ---


def test_build_spec_fails_on_unregistered_reference_image() -> None:
    images = (f"assets/personas/{HANDLE}/not_registered.png",)
    fakes = setup(EMBODIED, spec(reference_images=images))

    with pytest.raises(StepFailed, match="not among the persona's references"):
        run(EMBODIED, fakes)


def test_build_spec_fails_on_media_type_mismatch() -> None:
    fakes = setup(
        OTHER_CHARACTER,
        spec(media_type="image", duration_s=None, voice=None, narration_script=None),
    )

    with pytest.raises(StepFailed, match="does not match plan format"):
        run(OTHER_CHARACTER, fakes)
