"""What keeps embodied characters fictional and recognisable (ADR 0014)."""

import asyncio

import pytest

from genai_social.agents.reasoning.added_prompt import identity_prompt
from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.drafting_steps import inspect_media
from genai_social.agents.schemas.archetypes import EmbodiedModule
from genai_social.agents.schemas.drafting import (
    CharacterInspection,
)
from genai_social.agents.schemas.loop import GenerationSpec
from genai_social.agents.schemas.persona import Persona
from tests.factories import embodied_module, make_persona
from tests.fakes import FakeLLM
from tests.helpers import (
    EMBODIED,
    EMBODIED_KNOWLEDGE,
    IMAGE,
    character_inspection,
    run,
    setup,
)

PHRASE = "fictional person, must not resemble any real, identifiable person"
PHOTOREAL = make_persona(embodied_module(art_style="photoreal"))
EXTRA_CHECKS = ("no_real_person_likeness", "matches_references")


@pytest.mark.parametrize("persona", [EMBODIED, EMBODIED_KNOWLEDGE, PHOTOREAL])
def test_every_embodied_prompt_says_the_person_is_fictional(persona: Persona) -> None:
    fakes = setup(persona)
    assert run(persona, fakes).status == "submitted"
    [spec] = fakes.media.specs
    assert PHRASE in spec.prompt


def test_only_photoreal_prompts_ask_for_an_adult() -> None:
    assert isinstance(PHOTOREAL.module, EmbodiedModule)
    assert isinstance(EMBODIED.module, EmbodiedModule)
    assert f"(adult, {PHRASE})" in identity_prompt(PHOTOREAL.module)
    assert f"({PHRASE})" in identity_prompt(EMBODIED.module)


@pytest.mark.parametrize("check", EXTRA_CHECKS)
def test_a_likeness_or_a_drift_is_only_a_note(check: str) -> None:
    critique = character_inspection(failed=[check]).critique
    assert (critique.passed, critique.action) == (True, "accept")
    assert critique.issues == (f"{check}: seen",)


@pytest.mark.parametrize("check", [*EXTRA_CHECKS, "everyone_looks_adult"])
def test_flagged_media_goes_to_the_admin_with_its_note_and_is_paid_once(
    check: str,
) -> None:
    fakes = setup(EMBODIED, character_inspection(failed=[check]))
    fakes.media.previews = (IMAGE,)
    result = run(EMBODIED, fakes)
    assert (result.status, result.context.retries) == ("submitted", 0)
    assert len(fakes.media.specs) == 1 and fakes.llm.count(CharacterInspection) == 1
    assert result.context.media_critique is not None
    assert result.context.media_critique.issues == (f"{check}: seen",)


def test_a_character_without_references_cannot_be_submitted() -> None:
    fakes = setup(EMBODIED)
    fakes.media.previews = (IMAGE,)
    fakes.media.reference_images = ()
    with pytest.raises(StepFailed, match="no reference images"):
        run(EMBODIED, fakes)
    assert fakes.platform.submitted == []


def test_the_model_gets_the_references_first_and_only_judges_the_media() -> None:
    spec = GenerationSpec(
        media_type="video", prompt="a hike", duration_s=5, audio="ambient"
    )
    references, frames = (IMAGE,) * 3, (IMAGE,) * 5
    llm = FakeLLM([character_inspection(images=5)])
    result = asyncio.run(inspect_media(llm, PHOTOREAL, spec, frames, references))
    assert isinstance(result, CharacterInspection)
    [call] = llm.calls
    assert len(call.images) == 8
    assert "first 3 images are the main character's reference" in call.prompt
    assert "other 5 are the frames of the generated video" in call.prompt
    assert all(f"- {check}:" in call.prompt for check in EXTRA_CHECKS)
    assert "Never name or identify anyone" in call.prompt
    assert "clearly look adult" in call.prompt
    assert "- everyone_looks_adult:" in call.prompt
