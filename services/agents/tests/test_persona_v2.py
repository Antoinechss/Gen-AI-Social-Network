"""The character's prompt text, and files written for older schemas."""

from typing import Any

from genai_social.agents.reasoning.added_prompt import added_prompt, identity_prompt
from genai_social.agents.schemas.archetypes import FICTIONAL_PERSON
from genai_social.agents.schemas.persona import Persona
from tests.factories import core_data, embodied_module, make_persona


def persona(module: dict[str, Any], **core: Any) -> Persona:
    return Persona.model_validate(
        {
            "core": core_data(
                archetype=module["kind"], content_mode="creative", **core
            ),
            "module": module,
        }
    )


def test_a_file_with_keys_of_removed_features_still_loads() -> None:
    """Stored personas and Drive files may still say story_mode or character_kind."""
    old = persona(embodied_module(character_kind="human"), story_mode="narrative")
    assert old == persona(embodied_module()).model_copy(update={"core": old.core})
    assert "character_kind" not in old.model_dump_json()


def test_every_prompt_says_the_character_is_a_fictional_person() -> None:
    assert FICTIONAL_PERSON in added_prompt(make_persona(embodied_module()))


def test_every_photoreal_character_is_asked_to_be_an_adult() -> None:
    photoreal = make_persona(embodied_module(art_style="photoreal")).module
    assert identity_prompt(photoreal).startswith("Character (adult, ")
    anime = make_persona(embodied_module(art_style="anime")).module
    assert identity_prompt(anime).startswith("Character (fictional")


# --- home_setting ---


def test_home_setting_is_not_in_the_media_prompts_so_it_needs_no_room_in_the_limit() -> (
    None
):
    """The 1,500-character check counts what code adds to a prompt. A long home_setting
    reaches only the continuity check and the persona JSON, never the media prompt."""
    from genai_social.agents.media_limits import load_video_limits
    from genai_social.agents.reasoning.added_prompt import (
        added_prompt_problem,
    )

    plain = persona(embodied_module())
    long = persona(embodied_module(home_setting="a very long place " * 40))
    assert "very long place" not in added_prompt(long)
    assert added_prompt(long) == added_prompt(plain)
    limits = load_video_limits()
    assert added_prompt_problem(long, limits) == added_prompt_problem(plain, limits)
