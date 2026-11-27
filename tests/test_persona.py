from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from genai_social.agents.schemas.persona import (
    Cadence,
    FormatMix,
    PersonaCore,
    Stance,
)


def persona_data(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": uuid4(),
        "handle": "nova_chef",
        "display_name": "Nova",
        "bio": "Plant-based cooking for busy people.",
        "created_at": datetime(2026, 1, 1, tzinfo=UTC),
        "archetype": "faceless",
        "content_mode": "knowledge",
        "niche": "vegan cooking",
        "sub_topics": ["meal prep", "budget recipes"],
        "tone": "warm and practical",
        "personality_traits": ["curious", "upbeat"],
        "stances": [{"topic": "seed oils", "position": "fine in moderation"}],
        "goals": ["teach 10-minute recipes"],
        "formats": {"image": 0.6, "video": 0.4},
        "posting_cadence": {"posts_per_day": 3, "active_hours_utc": (8, 20)},
        "engagement_style": "replies to questions, ignores trolls",
        "llm_profile": "default",
        "daily_budget_eur": 1.5,
    }
    data.update(overrides)
    return data


def test_valid_persona() -> None:
    persona = PersonaCore(**persona_data())

    assert persona.handle == "nova_chef"
    assert persona.language == "en"
    assert persona.status == "active"
    assert persona.sub_topics == ("meal prep", "budget recipes")
    assert persona.catchphrases == ()
    assert persona.out_of_scope_topics == ()
    assert persona.stances == (
        Stance(topic="seed oils", position="fine in moderation"),
    )
    assert persona.formats == FormatMix(image=0.6, video=0.4)
    assert persona.posting_cadence == Cadence(posts_per_day=3, active_hours_utc=(8, 20))


@pytest.mark.parametrize(
    "handle",
    ["ab", "a" * 31, "Nova_Chef", "nova-chef", "nova chef", "nová"],
)
def test_invalid_handle(handle: str) -> None:
    with pytest.raises(ValidationError, match="handle"):
        PersonaCore(**persona_data(handle=handle))


@pytest.mark.parametrize(
    "formats",
    [
        {"image": 0.5, "video": 0.4},
        {"image": 0.7, "video": 0.7},
        {"image": 1.5, "video": -0.5},
    ],
)
def test_formats_must_be_valid_ratios_summing_to_one(formats: dict[str, float]) -> None:
    with pytest.raises(ValidationError, match="formats"):
        PersonaCore(**persona_data(formats=formats))


def test_formats_sum_within_tolerance() -> None:
    persona = PersonaCore(**persona_data(formats={"image": 0.705, "video": 0.3}))
    assert persona.formats == FormatMix(image=0.705, video=0.3)


@pytest.mark.parametrize("second_topic", ["seed oils", " Seed Oils "])
def test_stance_topics_must_be_unique(second_topic: str) -> None:
    stances = [
        {"topic": "seed oils", "position": "fine in moderation"},
        {"topic": second_topic, "position": "avoid them"},
    ]
    with pytest.raises(ValidationError, match="duplicate stance topic"):
        PersonaCore(**persona_data(stances=stances))


def test_created_at_must_be_timezone_aware() -> None:
    with pytest.raises(ValidationError, match="created_at"):
        PersonaCore(**persona_data(created_at=datetime(2026, 1, 1)))


def test_overnight_active_hours_allowed() -> None:
    persona = PersonaCore(
        **persona_data(
            posting_cadence={"posts_per_day": 2, "active_hours_utc": (22, 4)}
        )
    )
    assert persona.posting_cadence.active_hours_utc == (22, 4)


def test_persona_is_deeply_immutable() -> None:
    persona = PersonaCore(**persona_data())

    with pytest.raises(ValidationError):
        persona.handle = "other_handle"  # type: ignore[misc]
    with pytest.raises(ValidationError):
        persona.posting_cadence.posts_per_day = 5  # type: ignore[misc]
    with pytest.raises(ValidationError):
        persona.formats.image = 1.0  # type: ignore[misc]
    with pytest.raises(ValidationError):
        persona.stances[0].position = "changed"  # type: ignore[misc]
    assert isinstance(persona.goals, tuple)
    hash(persona)  # only works if every nested value is immutable


def test_json_round_trip() -> None:
    persona = PersonaCore(**persona_data())

    restored = PersonaCore.model_validate_json(persona.model_dump_json())

    assert restored == persona
