"""Pydantic schema for an AI influencer persona.

Personas are static: once created they never change. Only memory evolves.
Every model here is frozen and every collection is a tuple, so a persona is
deeply immutable (and hashable).
"""

import math
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from genai_social.agents.schemas.archetypes import (
    ArchetypeModule,
    EmbodiedModule,
    FacelessModule,
    reference_image_handle,
)
from genai_social.agents.schemas.shared import KnowledgeConfig, asset_handle

HANDLE_PATTERN = r"^[a-z0-9_]{3,30}$"
FORMATS_SUM_TOLERANCE = 0.01

HourUTC = Annotated[int, Field(ge=0, le=23)]
Ratio = Annotated[float, Field(ge=0, le=1)]
PostIdea = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]


class Cadence(BaseModel):
    """How often and when a persona posts.

    `active_hours_utc` is a (start, end) pair of UTC hours. When start > end
    the window runs overnight: (22, 4) means 22:00 through 04:00 UTC.
    """

    model_config = ConfigDict(frozen=True)

    posts_per_day: int = Field(
        ge=1, le=10, description="Number of posts per day, between 1 and 10."
    )
    active_hours_utc: tuple[HourUTC, HourUTC] = Field(
        description="(start, end) UTC hours for posting; start > end wraps past midnight."
    )


class Stance(BaseModel):
    """A position the persona defends on a given topic."""

    model_config = ConfigDict(frozen=True)

    topic: str = Field(description="Subject of the stance, e.g. 'seed oils'.")
    position: str = Field(description="The position the persona defends on that topic.")


class FormatMix(BaseModel):
    """Share of posts per format; ratios in [0, 1] summing to 1.0 (± 0.01)."""

    model_config = ConfigDict(frozen=True)

    image: Ratio = Field(
        description="Share of image posts, 0-1; image + video must equal 1."
    )
    video: Ratio = Field(
        description="Share of video posts, 0-1; image + video must equal 1."
    )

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
    id: UUID = Field(description="Unique persona identifier.")
    handle: str = Field(
        pattern=HANDLE_PATTERN,
        description="Unique public handle: 3-30 lowercase letters, digits or underscores.",
    )
    display_name: str = Field(description="Name shown on the profile.")
    bio: str = Field(
        max_length=300,
        description="Short profile bio shown to followers, at most 300 characters.",
    )
    language: Literal["en"] = Field(
        default="en", description="Language of all content; English only for now."
    )
    created_at: AwareDatetime = Field(
        description="Creation timestamp, ISO 8601 with timezone."
    )

    # --- Positioning: what kind of persona it is and what it talks about ---
    archetype: Literal["embodied", "partial", "faceless"] = Field(
        description="On-screen presence: full character, partial presence, or none."
    )
    content_mode: Literal["persona", "knowledge", "creative"] = Field(
        description="What drives content: personality, factual knowledge, or creative work."
    )
    story_mode: Literal["narrative", "topic"] = Field(
        default="narrative",
        description="Story arcs ('narrative') or a topic queue ('topic'); see below.",
    )
    """Left out, it is 'narrative' for embodied and partial personas and 'topic' for
    faceless ones (see the validator below). #55 builds the two modes on it."""
    niche: str = Field(
        description="Main subject area the persona is known for, e.g. 'vegan cooking'."
    )
    sub_topics: tuple[str, ...] = Field(
        min_length=1,
        description="Specific recurring topics within the niche; at least one.",
    )

    # --- Voice: how it speaks and what it will or won't say ---
    tone: str = Field(description="Overall tone of voice, e.g. 'warm and practical'.")
    personality_traits: tuple[str, ...] = Field(
        description="Adjectives describing the persona's personality."
    )
    catchphrases: tuple[str, ...] = Field(
        default=(),
        description="Recurring phrases the persona uses in posts and replies.",
    )
    out_of_scope_topics: tuple[str, ...] = Field(
        default=(), description="Topics the persona must never post or comment about."
    )
    stances: tuple[Stance, ...] = Field(
        default=(), description="Opinions the persona defends; at most one per topic."
    )

    # --- Behaviour: what it tries to achieve and how it publishes/engages ---
    goals: tuple[str, ...] = Field(
        min_length=1,
        description="What the persona tries to achieve with its content; at least one.",
    )
    starter_post_ideas: tuple[PostIdea, ...] = Field(
        default=(),
        description="Short topics for the first posts: each used once, in order.",
    )
    formats: FormatMix = Field(description="Target share of image versus video posts.")
    posting_cadence: Cadence = Field(
        description="How many posts per day and during which UTC hours."
    )
    engagement_style: str = Field(
        description="How the persona interacts with comments and other accounts."
    )

    # --- Runtime: operational settings for the agent driving the persona ---
    llm_profile: str = Field(
        description="Name of the LiteLLM model profile used for reasoning."
    )
    daily_budget_eur: float = Field(
        gt=0, description="Maximum daily spend on LLM and media generation, in euros."
    )
    status: Literal["active", "paused"] = Field(
        default="active",
        description="Whether the persona's agent is currently publishing.",
    )

    @model_validator(mode="before")
    @classmethod
    def _default_story_mode(cls, data: Any) -> Any:
        """Older files have no story_mode: it follows from the archetype."""
        if isinstance(data, dict) and data.get("story_mode") is None:
            data = dict(data)
            data.pop("story_mode", None)
            if data.get("archetype") == "faceless":
                data["story_mode"] = "topic"
        return data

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


class Persona(BaseModel):
    """A complete persona: core identity, archetype module and optional knowledge."""

    model_config = ConfigDict(frozen=True)

    core: PersonaCore = Field(
        description="Identity, positioning, voice, behaviour and runtime settings."
    )
    module: ArchetypeModule = Field(
        description="Archetype-specific settings; its kind must equal core.archetype."
    )
    knowledge: KnowledgeConfig | None = Field(
        default=None,
        description="Knowledge grounding; required for content_mode 'knowledge', else null.",
    )

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        core, module = self.core, self.module

        if core.archetype != module.kind:
            raise ValueError(
                f"core.archetype is {core.archetype!r} but module.kind is "
                f"{module.kind!r}; they must match"
            )

        if core.content_mode == "knowledge":
            if self.knowledge is None:
                raise ValueError("content_mode 'knowledge' requires a knowledge config")
            if not self.knowledge.fact_check:
                raise ValueError(
                    "content_mode 'knowledge' requires knowledge.fact_check=True"
                )
        elif self.knowledge is not None:
            raise ValueError(
                f"knowledge config is only allowed with content_mode 'knowledge', "
                f"got {core.content_mode!r}"
            )

        clip = module.voice.clip if module.voice else None
        if clip and asset_handle(clip) != core.handle:
            raise ValueError(
                f"the voice clip must be under assets/personas/{core.handle}/, "
                f"got {clip!r}"
            )

        if isinstance(module, FacelessModule):
            paths = [*module.style_reference_images]
            if module.overlay_template and module.overlay_template.signature_image:
                paths.append(module.overlay_template.signature_image)
            foreign = [
                path
                for path in paths
                if asset_handle(path) != core.handle  # also paths outside assets/
            ]
            if foreign:
                raise ValueError(
                    f"style_reference_images and the signature image must live under "
                    f"assets/personas/{core.handle}/, got {foreign}"
                )

        if isinstance(module, EmbodiedModule):
            foreign = [
                path
                for path in module.reference_images
                if reference_image_handle(path) != core.handle
            ]
            if foreign:
                raise ValueError(
                    f"reference_images must live under "
                    f"assets/personas/{core.handle}/, got {foreign}"
                )

        return self
