"""Valid input data for persona models; override fields per test."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from genai_social.agents.schemas.persona import Persona

HANDLE = "nova_chef"


def core_data(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": uuid4(),
        "handle": HANDLE,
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


VOICE: dict[str, Any] = {
    "voice_id": "nova-v1",
    "voice_description": "bright, friendly, slight rasp",
    "speaking_pace": "medium",
}

KNOWLEDGE: dict[str, Any] = {"knowledge_sources": ["usda_fooddata", "nhs_eatwell"]}


def embodied_module(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "kind": "embodied",
        "art_style": "stylised_3d",
        "character_description": "cheerful chef with a green bandana",
        "reference_images": [
            f"assets/personas/{HANDLE}/front.png",
            f"assets/personas/{HANDLE}/side.png",
            f"assets/personas/{HANDLE}/kitchen.png",
        ],
        "signature_elements": ["green bandana", "wooden spoon"],
        "home_setting": "sunny loft kitchen",
        "backstory": "Left a restaurant job to teach home cooking.",
        "voice": VOICE,
    }
    data.update(overrides)
    return data


def partial_module(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "kind": "partial",
        "presence_type": "hands",
        "visual_signature": "tattooed hands, marble countertop",
        "narration_style": "calm step-by-step voice-over",
        "voice": VOICE,
    }
    data.update(overrides)
    return data


def faceless_module(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "kind": "faceless",
        "visual_style": "flat-lay top-down shots, pastel palette",
        "format_templates": ["recipe card carousel", "60s ingredient swap reel"],
    }
    data.update(overrides)
    return data


def make_persona(
    module: dict[str, Any],
    content_mode: str = "persona",
    knowledge: dict[str, Any] | None = None,
) -> Persona:
    core = core_data(archetype=module["kind"], content_mode=content_mode)
    return Persona.model_validate(
        {"core": core, "module": module, "knowledge": knowledge}
    )
