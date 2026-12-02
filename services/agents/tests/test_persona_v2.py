"""Persona schema v2: story_mode, the faceless module's rendering fields and the
character kind. Files written before them must still import."""

from typing import Any

import pytest
from pydantic import ValidationError

from genai_social.agents.reasoning.added_prompt import (
    added_prompt,
    identity_prompt,
    safeguard,
    signature_prompt,
)
from genai_social.agents.schemas.archetypes import (
    FICTIONAL_CHARACTER,
    FICTIONAL_PERSON,
    EmbodiedModule,
    FacelessModule,
    PartialModule,
)
from genai_social.agents.schemas.persona import Persona
from tests.factories import (
    HANDLE,
    core_data,
    embodied_module,
    faceless_module,
    make_persona,
    partial_module,
)


def persona(module: dict[str, Any], **core: Any) -> Persona:
    return Persona.model_validate(
        {
            "core": core_data(
                archetype=module["kind"], content_mode="creative", **core
            ),
            "module": module,
        }
    )


@pytest.mark.parametrize(
    ("module", "expected"),
    [
        (embodied_module(), "narrative"),
        (partial_module(), "narrative"),
        (faceless_module(), "topic"),
    ],
    ids=["embodied", "partial", "faceless"],
)
def test_story_mode_follows_the_archetype_when_left_out(
    module: dict[str, Any], expected: str
) -> None:
    assert persona(module).core.story_mode == expected


def test_a_story_mode_that_is_set_is_kept() -> None:
    assert (
        persona(faceless_module(), story_mode="narrative").core.story_mode
        == "narrative"
    )
    assert persona(embodied_module(), story_mode="topic").core.story_mode == "topic"
    assert persona(faceless_module(), story_mode=None).core.story_mode == "topic"


def test_an_unknown_story_mode_is_refused() -> None:
    with pytest.raises(ValidationError):
        persona(embodied_module(), story_mode="saga")


def test_files_from_before_v2_still_import() -> None:
    """None of the new keys: that is what every existing persona file looks like."""
    old = persona(faceless_module())
    module = old.module
    assert isinstance(module, FacelessModule)
    assert (
        module.render_mode,
        module.overlay_template,
        module.style_reference_images,
    ) == (
        "generate",
        None,
        (),
    )
    raw = old.model_dump_json()
    assert Persona.model_validate_json(raw) == old
    assert isinstance(persona(embodied_module()).module, EmbodiedModule)


def test_a_faceless_persona_can_have_everything_v2_adds() -> None:
    folder = f"assets/personas/{HANDLE}"
    made = persona(
        faceless_module(
            render_mode="code_maps",
            overlay_template={
                "signature_text": "@nova",
                "signature_image": f"{folder}/logo.png",
            },
            style_reference_images=[f"{folder}/style1.png", f"{folder}/style2.png"],
        )
    )
    module = made.module
    assert isinstance(module, FacelessModule)
    assert module.render_mode == "code_maps"
    assert module.overlay_template is not None
    assert module.overlay_template.title is not None  # slots have defaults
    assert len(module.style_reference_images) == 2


@pytest.mark.parametrize(
    "module",
    [
        faceless_module(style_reference_images=["assets/personas/someone_else/a.png"]),
        faceless_module(style_reference_images=["../escape.png"]),
        faceless_module(style_reference_images=["/etc/passwd"]),
        faceless_module(
            style_reference_images=[f"assets/personas/{HANDLE}/{n}.png" for n in "abcd"]
        ),
        faceless_module(
            overlay_template={"signature_image": "assets/personas/other/x.png"}
        ),
        faceless_module(overlay_template={"signature_image": "logo.png"}),
    ],
    ids=["other persona", "dots", "absolute", "four", "other logo", "no folder"],
)
def test_a_faceless_persona_only_uses_its_own_images(module: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        persona(module)


@pytest.mark.parametrize(
    "template",
    [
        {"title": {"position": "top", "color": "red"}},
        {"title": {"position": "top", "size_pct": 40}},
        {"title": {"position": "nowhere"}},
        {"signature_text": "x" * 41},
    ],
)
def test_an_overlay_template_is_checked(template: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        persona(faceless_module(overlay_template=template))


# --- The safeguard in character prompts ---


def kind_of(kind: str, art_style: str = "stylised_3d") -> EmbodiedModule:
    made = make_persona(embodied_module(character_kind=kind, art_style=art_style))
    assert isinstance(made.module, EmbodiedModule)
    return made.module


def test_a_human_character_keeps_the_fictional_person_safeguard() -> None:
    module = kind_of("human")
    assert safeguard(module) == FICTIONAL_PERSON
    assert FICTIONAL_PERSON in identity_prompt(module)
    assert FICTIONAL_CHARACTER not in identity_prompt(module)


@pytest.mark.parametrize("kind", ["animal", "non_human"])
def test_animals_and_other_characters_get_their_own_safeguard(kind: str) -> None:
    module = kind_of(kind)
    assert safeguard(module) == FICTIONAL_CHARACTER
    assert FICTIONAL_CHARACTER in identity_prompt(module)
    assert FICTIONAL_PERSON not in identity_prompt(module)


def test_the_new_safeguard_names_both_people_and_animals() -> None:
    for word in ("original design", "real person", "animal"):
        assert word in FICTIONAL_CHARACTER


def test_every_photoreal_character_is_asked_to_be_an_adult() -> None:
    for kind in ("human", "animal", "non_human"):
        prompt = identity_prompt(kind_of(kind, "photoreal"))
        assert prompt.startswith("Character (adult, "), kind
    assert identity_prompt(kind_of("human", "anime")).startswith("Character (fictional")


def test_a_character_kind_that_is_left_out_is_human() -> None:
    assert (
        make_persona(embodied_module()).module.model_dump()["character_kind"] == "human"
    )


def test_a_mascot_is_a_character_but_hands_and_voices_are_not() -> None:
    mascot = make_persona(
        partial_module(presence_type="mascot"), content_mode="creative"
    )
    hands = make_persona(partial_module(presence_type="hands"), content_mode="creative")
    assert isinstance(mascot.module, PartialModule)
    assert isinstance(hands.module, PartialModule)
    assert FICTIONAL_CHARACTER in signature_prompt(mascot.module)
    assert safeguard(hands.module) is None
    assert FICTIONAL_CHARACTER not in signature_prompt(hands.module)
    assert FICTIONAL_CHARACTER in added_prompt(mascot)


def test_what_the_safeguard_adds_counts_in_the_character_limit() -> None:
    animal = make_persona(embodied_module(character_kind="animal"))
    human = make_persona(embodied_module())
    assert len(added_prompt(animal)) > len(added_prompt(human))  # the longer words
