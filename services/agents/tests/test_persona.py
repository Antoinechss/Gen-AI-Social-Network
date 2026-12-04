from datetime import datetime

import pytest
from pydantic import ValidationError

from genai_social.agents.schemas.persona import (
    Cadence,
    PersonaCore,
    Stance,
)
from tests.factories import core_data


def test_valid_persona() -> None:
    persona = PersonaCore(**core_data())

    assert persona.handle == "nova_chef"
    assert persona.language == "en"
    assert persona.status == "active"
    assert persona.sub_topics == ("meal prep", "budget recipes")
    assert persona.catchphrases == ()
    assert persona.out_of_scope_topics == ()
    assert persona.stances == (
        Stance(topic="seed oils", position="fine in moderation"),
    )
    assert persona.posting_cadence == Cadence(posts_per_day=3, active_hours_utc=(8, 20))


@pytest.mark.parametrize(
    "handle",
    ["ab", "a" * 31, "Nova_Chef", "nova-chef", "nova chef", "nová", "nova_chef\n"],
)
def test_invalid_handle(handle: str) -> None:
    with pytest.raises(ValidationError, match="handle"):
        PersonaCore(**core_data(handle=handle))


def test_a_persona_saved_with_a_format_mix_still_loads_without_it() -> None:
    """Rows, recorded workflow inputs and Drive files from before it was removed."""
    persona = PersonaCore(**core_data(formats={"image": 0.1, "video": 0.9}))

    assert "formats" not in persona.model_dump()


@pytest.mark.parametrize("second_topic", ["seed oils", " Seed Oils "])
def test_stance_topics_must_be_unique(second_topic: str) -> None:
    stances = [
        {"topic": "seed oils", "position": "fine in moderation"},
        {"topic": second_topic, "position": "avoid them"},
    ]
    with pytest.raises(ValidationError, match="duplicate stance topic"):
        PersonaCore(**core_data(stances=stances))


def test_created_at_must_be_timezone_aware() -> None:
    with pytest.raises(ValidationError, match="created_at"):
        PersonaCore(**core_data(created_at=datetime(2026, 1, 1)))


def test_overnight_active_hours_allowed() -> None:
    persona = PersonaCore(
        **core_data(posting_cadence={"posts_per_day": 2, "active_hours_utc": (22, 4)})
    )
    assert persona.posting_cadence.active_hours_utc == (22, 4)


def test_persona_is_deeply_immutable() -> None:
    persona = PersonaCore(**core_data())

    with pytest.raises(ValidationError):
        persona.handle = "other_handle"  # type: ignore[misc]
    with pytest.raises(ValidationError):
        persona.posting_cadence.posts_per_day = 5  # type: ignore[misc]
    with pytest.raises(ValidationError):
        persona.posting_cadence.posts_per_day = 1  # type: ignore[misc]
    with pytest.raises(ValidationError):
        persona.stances[0].position = "changed"  # type: ignore[misc]
    assert isinstance(persona.goals, tuple)
    hash(persona)  # only works if every nested value is immutable


def test_json_round_trip() -> None:
    persona = PersonaCore(**core_data())

    restored = PersonaCore.model_validate_json(persona.model_dump_json())

    assert restored == persona
