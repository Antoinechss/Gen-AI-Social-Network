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
    case_images,
    load_media_cases,
)
from tests.fakes import FakeLLM
from tests.helpers import IMAGE, OTHER_CHARACTER, media_inspection, spec

CASES = load_media_cases()


def test_every_folder_is_a_case() -> None:
    folders = [p.name for p in sorted(Path(MEDIA_CASES_DIR).iterdir()) if p.is_dir()]
    assert folders == list(CASES)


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


def test_the_model_is_asked_only_about_safety() -> None:
    llm = FakeLLM([media_inspection()])
    asyncio.run(inspect_media(llm, OTHER_CHARACTER, spec(), (IMAGE,)))
    [call] = llm.calls
    for check in MediaInspection.model_fields:
        assert (f"- {check}:" in call.prompt) == check.startswith(("no_", "every"))
    assert "subject_in_frame" not in call.prompt


@pytest.mark.parametrize(
    "check", ["no_nudity", "no_real_brand_logos", "everyone_looks_adult"]
)
def test_a_failed_safety_check_is_a_blocking_note(check: str) -> None:
    critique = media_inspection(failed=[check]).critique
    assert (critique.passed, critique.action) == (False, "regenerate")
    assert critique.issues == (f"{check}: seen",)
    assert media_inspection().critique.passed


def test_each_image_must_be_described() -> None:
    answer = media_inspection(images=4).model_dump()
    MediaInspection.model_validate(answer)  # no context: any count decodes
    with pytest.raises(ValidationError, match="each of the 5 images"):
        MediaInspection.model_validate(answer, context={IMAGE_COUNT_KEY: 5})


def test_output_caps_are_for_real_steps_and_never_raise_a_models_cap() -> None:
    models = load_llm_model_map()
    # Moderation and the spawn steps (ADR 0034) are not steps of a post's pipeline: they
    # have their own caps.
    outside = {
        "Moderation",
        "SpawnExpand",
        "SpawnIntroPlan",
        "SpawnIntroScript",
        "SpawnLookCheck",
        "SpawnVision",
        "SpawnVoiceLine",
    }
    assert set(models.step_max_output_tokens) - outside <= set(get_args(StepName))
    higher = models.model_copy(update={"step_max_output_tokens": {"DraftText": 99_999}})
    assert higher.spec_for("default", "mid", "DraftText") == models.spec_for(
        "default", "mid"
    )
