from typing import Any

import pytest
from pydantic import ValidationError

from genai_social.agents.schemas.archetypes import (
    EmbodiedModule,
    FacelessModule,
    PartialModule,
)
from genai_social.agents.schemas.persona import Persona
from tests.factories import (
    KNOWLEDGE,
    core_data,
    embodied_module,
    faceless_module,
    partial_module,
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


# --- One valid persona per archetype ---


def test_valid_embodied_persona() -> None:
    persona = make_persona(embodied_module())
    assert isinstance(persona.module, EmbodiedModule)
    assert persona.knowledge is None


def test_valid_partial_persona() -> None:
    persona = make_persona(partial_module(), content_mode="creative")
    assert isinstance(persona.module, PartialModule)


def test_valid_faceless_knowledge_persona() -> None:
    persona = make_persona(
        faceless_module(), content_mode="knowledge", knowledge=KNOWLEDGE
    )
    assert isinstance(persona.module, FacelessModule)
    assert persona.module.voice is None
    assert persona.knowledge is not None
    assert persona.knowledge.fact_check is True


def test_persona_json_round_trip_and_hashable() -> None:
    persona = make_persona(embodied_module())
    assert Persona.model_validate_json(persona.model_dump_json()) == persona
    hash(persona)


# --- Cross-validation rules ---


def test_rule1_archetype_must_match_module_kind() -> None:
    with pytest.raises(ValidationError, match="core.archetype is 'faceless'"):
        make_persona(embodied_module(), archetype="faceless")


def test_rule2_knowledge_mode_requires_knowledge() -> None:
    with pytest.raises(ValidationError, match="requires a knowledge config"):
        make_persona(faceless_module(), content_mode="knowledge", knowledge=None)


def test_rule2_knowledge_mode_requires_fact_check() -> None:
    knowledge = {**KNOWLEDGE, "fact_check": False}
    with pytest.raises(ValidationError, match="fact_check=True"):
        make_persona(faceless_module(), content_mode="knowledge", knowledge=knowledge)


def test_rule3_knowledge_forbidden_outside_knowledge_mode() -> None:
    with pytest.raises(
        ValidationError, match="only allowed with content_mode 'knowledge'"
    ):
        make_persona(faceless_module(), content_mode="creative", knowledge=KNOWLEDGE)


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


def test_unknown_module_kind_rejected() -> None:
    with pytest.raises(ValidationError, match="union_tag_invalid|does not match any"):
        make_persona({**faceless_module(), "kind": "hologram"}, archetype="faceless")
