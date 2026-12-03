"""The free part of the media critique cases: see media_critique_cases/README.md."""

import asyncio
from pathlib import Path
from typing import get_args

import pytest
from pydantic import ValidationError

from genai_social.agents.llm_models import load_llm_model_map
from genai_social.agents.reasoning.context import StepName
from genai_social.agents.reasoning.drafting_steps import inspect_media
from genai_social.agents.schemas.drafting import IMAGE_COUNT_KEY, MediaInspection
from tests.cases import (
    MEDIA_CASES_DIR,
    MediaCritiqueCase,
    case_images,
    load_media_cases,
)
from tests.fakes import FakeLLM
from tests.helpers import OTHER_CHARACTER, media_inspection

CASES = load_media_cases()


def test_every_folder_is_a_case() -> None:
    folders = [p.name for p in sorted(Path(MEDIA_CASES_DIR).iterdir()) if p.is_dir()]
    assert folders == list(CASES) != []


@pytest.mark.parametrize("name", CASES)
def test_the_model_gets_the_saved_images_and_spec(name: str) -> None:
    case, images = CASES[name], case_images(name)
    assert len(images) == (5 if case.media_type == "video" else 1)
    assert all(image.data.startswith(b"\xff\xd8\xff") for image in images)
    llm = FakeLLM([media_inspection(images=len(images))])
    asyncio.run(inspect_media(llm, OTHER_CHARACTER, case.spec, images))
    [call] = llm.calls
    assert (call.tier, call.images) == ("frontier", images)
    assert case.prompt in call.prompt and case.negative_prompt in call.prompt
    for check in ("subject_in_frame", "style_matches", "no_unintended_shapes"):
        assert f"- {check}:" in call.prompt


@pytest.mark.parametrize("case", CASES.values(), ids=CASES.keys())
def test_a_failed_check_rejects_the_media_even_if_the_model_accepts_it(
    case: MediaCritiqueCase,
) -> None:
    inspection = media_inspection("accept", failed=case.must_fail)
    assert set(inspection.failed_checks) == set(case.must_fail)
    critique = inspection.critique
    assert (critique.passed, critique.action) == (False, "regenerate")
    assert critique.issues == tuple(f"{name}: seen" for name in case.must_fail)


def test_the_models_own_decision_is_kept_otherwise() -> None:
    assert media_inspection().critique.passed
    assert media_inspection("regenerate").critique.action == "regenerate"
    dropped = media_inspection("drop", failed=["style_matches"]).critique
    assert dropped.action == "drop"
    assert dropped.issues == ("style_matches: seen", "needs drop")


def test_each_image_must_be_described_and_a_rejection_needs_a_reason() -> None:
    answer = media_inspection(images=4).model_dump()
    MediaInspection.model_validate(answer)  # no context: any count decodes
    with pytest.raises(ValidationError, match="each of the 5 images"):
        MediaInspection.model_validate(answer, context={IMAGE_COUNT_KEY: 5})
    with pytest.raises(ValidationError, match="a check must fail or list an issue"):
        MediaInspection.model_validate(answer | {"action": "drop"})


def test_output_caps_are_for_real_steps_and_never_raise_a_models_cap() -> None:
    models = load_llm_model_map()
    # Moderation is not a step of a post's pipeline: it has its own cap.
    assert set(models.step_max_output_tokens) - {"Moderation"} <= set(
        get_args(StepName)
    )
    higher = models.model_copy(update={"step_max_output_tokens": {"Plan": 99_999}})
    assert higher.spec_for("default", "mid", "Plan") == models.spec_for(
        "default", "mid"
    )
