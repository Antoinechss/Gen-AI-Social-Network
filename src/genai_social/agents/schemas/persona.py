"""Pydantic schema for an AI influencer persona.

Personas are static: once created they never change. Only memory evolves.
Every model here is frozen and every collection is a tuple, so a persona is
deeply immutable (and hashable).
"""

import math
import re
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

HANDLE_PATTERN = re.compile(r"^[a-z0-9_]{3,30}$")
FORMATS_SUM_TOLERANCE = 0.01

HourUTC = Annotated[int, Field(ge=0, le=23)]
Ratio = Annotated[float, Field(ge=0, le=1)]


class Cadence(BaseModel):
    """How often and when a persona posts.

    `active_hours_utc` is a (start, end) pair of UTC hours. When start > end
    the window runs overnight: (22, 4) means 22:00 through 04:00 UTC.
    """

    model_config = ConfigDict(frozen=True)

    posts_per_day: int = Field(ge=1, le=10)
    active_hours_utc: tuple[HourUTC, HourUTC]


class Stance(BaseModel):
    """A position the persona defends on a given topic."""

    model_config = ConfigDict(frozen=True)

    topic: str
    position: str


class FormatMix(BaseModel):
    """Share of posts per format; ratios in [0, 1] summing to 1.0 (± 0.01)."""

    model_config = ConfigDict(frozen=True)

    image: Ratio
    video: Ratio

    @model_validator(mode="after")
    def _check_sum(self) -> Self:
        total = self.image + self.video
        if not math.isclose(total, 1.0, abs_tol=FORMATS_SUM_TOLERANCE):
            raise ValueError(
                f"format ratios must sum to 1.0 (± {FORMATS_SUM_TOLERANCE}), got {total}"
            )
        return self


class PersonaCore(BaseModel):
    """Immutable definition of an AI influencer persona.

    Field groups:
        Identity: who the persona is and how it appears on the network.
        Positioning: what kind of persona it is and what it talks about.
        Voice: how it speaks and what it will or won't say.
        Behaviour: what it tries to achieve and how it publishes and engages.
        Runtime: operational settings for the agent driving the persona.
    """

    model_config = ConfigDict(frozen=True)

    # --- Identity: who the persona is and how it appears on the network ---
    id: UUID
    handle: str
    display_name: str
    bio: str = Field(max_length=300)
    language: Literal["en"] = "en"
    created_at: AwareDatetime

    # --- Positioning: what kind of persona it is and what it talks about ---
    archetype: Literal["embodied", "partial", "faceless"]
    content_mode: Literal["persona", "knowledge", "creative"]
    niche: str
    sub_topics: tuple[str, ...] = Field(min_length=1)

    # --- Voice: how it speaks and what it will or won't say ---
    tone: str
    personality_traits: tuple[str, ...]
    catchphrases: tuple[str, ...] = ()
    out_of_scope_topics: tuple[str, ...] = ()
    stances: tuple[Stance, ...] = ()
    """Positions the persona defends; at most one per topic (case-insensitive)."""

    # --- Behaviour: what it tries to achieve and how it publishes/engages ---
    goals: tuple[str, ...] = Field(min_length=1)
    formats: FormatMix
    posting_cadence: Cadence
    engagement_style: str

    # --- Runtime: operational settings for the agent driving the persona ---
    llm_profile: str
    daily_budget_eur: float = Field(gt=0)
    status: Literal["active", "paused"] = "active"

    @field_validator("handle")
    @classmethod
    def _check_handle(cls, value: str) -> str:
        if not HANDLE_PATTERN.fullmatch(value):
            raise ValueError(
                "handle must be 3-30 chars of lowercase letters, digits or '_'"
            )
        return value

    @field_validator("stances")
    @classmethod
    def _check_unique_stance_topics(
        cls, value: tuple[Stance, ...]
    ) -> tuple[Stance, ...]:
        seen: set[str] = set()
        for stance in value:
            key = stance.topic.strip().casefold()
            if key in seen:
                raise ValueError(f"duplicate stance topic: {stance.topic!r}")
            seen.add(key)
        return value
