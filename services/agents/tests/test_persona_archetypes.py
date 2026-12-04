from typing import Any

import pytest
from pydantic import ValidationError

from genai_social.agents.schemas.archetypes import EmbodiedModule
from genai_social.agents.schemas.persona import Persona
from tests.factories import (
    KNOWLEDGE,
    core_data,
    embodied_module,
)


def make_persona(
    module: dict[str, Any],
    content_mode: str = "persona",
    knowledge: dict[str, Any] | None = None,
    **core_overrides: Any,
) -> Persona:
    core = core_data(archetype=module["kind"], content_mode=content_mode)
    core.update(core_overrides)
    return Persona.model_validate(
        {"core": core, "module": module, "knowledge": knowledge}
    )


# --- Valid personas ---


def test_valid_character_persona() -> None:
    persona = make_persona(embodied_module())
    assert isinstance(persona.module, EmbodiedModule)
    assert persona.knowledge is None


def test_valid_knowledge_persona() -> None:
    persona = make_persona(
        embodied_module(), content_mode="knowledge", knowledge=KNOWLEDGE
    )
    assert persona.knowledge is not None
    assert persona.knowledge.fact_check is True


def test_persona_json_round_trip_and_hashable() -> None:
    persona = make_persona(embodied_module())
    assert Persona.model_validate_json(persona.model_dump_json()) == persona
    hash(persona)


# --- Cross-validation rules ---


@pytest.mark.parametrize("archetype", ["partial", "faceless"])
def test_only_characters_are_personas(archetype: str) -> None:
    """ADR 0028: human influencers only."""
    with pytest.raises(ValidationError, match="archetype"):
        make_persona(embodied_module(), archetype=archetype)
    with pytest.raises(ValidationError, match="kind"):
        make_persona({**embodied_module(), "kind": archetype}, archetype="embodied")


def test_rule2_knowledge_mode_requires_knowledge() -> None:
    with pytest.raises(ValidationError, match="requires a knowledge config"):
        make_persona(embodied_module(), content_mode="knowledge", knowledge=None)


def test_rule2_knowledge_mode_requires_fact_check() -> None:
    knowledge = {**KNOWLEDGE, "fact_check": False}
    with pytest.raises(ValidationError, match="fact_check=True"):
        make_persona(embodied_module(), content_mode="knowledge", knowledge=knowledge)


def test_rule3_knowledge_forbidden_outside_knowledge_mode() -> None:
    with pytest.raises(
        ValidationError, match="only allowed with content_mode 'knowledge'"
    ):
        make_persona(embodied_module(), content_mode="creative", knowledge=KNOWLEDGE)


def test_photoreal_characters_are_allowed() -> None:
    """ADR 0014: what keeps them safe is in the prompts, the critique and the review."""
    module = make_persona(embodied_module(art_style="photoreal")).module
    assert isinstance(module, EmbodiedModule) and module.art_style == "photoreal"


def test_rule5_reference_images_must_belong_to_handle() -> None:
    images = [f"assets/personas/someone_else/{i}.png" for i in range(3)]
    with pytest.raises(ValidationError, match="assets/personas/nova_chef/"):
        make_persona(embodied_module(reference_images=images))


# --- Field-level checks on modules ---


@pytest.mark.parametrize(
    "images",
    [
        ["assets/personas/nova_chef/a.png"] * 2,  # too few
        [f"assets/personas/nova_chef/{i}.png" for i in range(6)],  # too many
        ["/assets/personas/nova_chef/a.png"] * 3,  # absolute
        ["assets/personas/nova_chef/../x/a.png"] * 3,  # escapes handle dir
        ["assets/personas/nova_chef"] * 3,  # no file under handle dir
        ["images/nova_chef/a.png"] * 3,  # wrong root
    ],
)
def test_reference_images_field_validation(images: list[str]) -> None:
    with pytest.raises(ValidationError, match="reference_images"):
        make_persona(embodied_module(reference_images=images))
