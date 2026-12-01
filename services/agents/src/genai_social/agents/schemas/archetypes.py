"""Archetype-specific persona modules, discriminated on `kind`."""

from pathlib import PurePosixPath
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from genai_social.agents.schemas.shared import (
    ASSETS_ROOT,
    VoiceProfile,
    asset_handle,
)


def _check_reference_image(path: str) -> str:
    if asset_handle(path) is None:
        raise ValueError(
            f"reference image must be a relative path under "
            f"{ASSETS_ROOT}/<handle>/, got {path!r}"
        )
    return path


ReferenceImage = Annotated[str, AfterValidator(_check_reference_image)]


def reference_image_handle(path: str) -> str:
    """Return the <handle> directory of a validated reference image path."""
    return PurePosixPath(path).parts[len(ASSETS_ROOT.parts)]


FICTIONAL_PERSON = "fictional person, must not resemble any real, identifiable person"
"""In every prompt that generates an embodied persona (ADR 0014). Paid media clients
refuse prompts without it."""


class EmbodiedModule(BaseModel):
    """A persona with a recurring, visible character."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["embodied"] = Field(
        description="Archetype discriminator; must equal core.archetype."
    )
    art_style: Literal["stylised_3d", "anime", "illustrated", "photoreal"] = Field(
        description="Rendering style of the character; 'photoreal' is for fictional adults only."
    )
    character_description: str = Field(
        description="Physical appearance of the character, kept consistent across posts."
    )
    reference_images: tuple[ReferenceImage, ...] = Field(
        min_length=3,
        max_length=5,
        description="3-5 image paths under assets/personas/<handle>/ for visual consistency.",
    )
    signature_elements: tuple[str, ...] = Field(
        description="Recurring visual details, e.g. clothing or props, identifying the character."
    )
    home_setting: str = Field(
        description="Default location where the character appears."
    )
    backstory: str = Field(
        description="Short fictional background explaining the character's perspective."
    )
    voice: VoiceProfile = Field(description="Voice used when the character speaks.")


class PartialModule(BaseModel):
    """A persona present through a voice, hands, POV or mascot, never a full face."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["partial"] = Field(
        description="Archetype discriminator; must equal core.archetype."
    )
    presence_type: Literal["voice_only", "hands", "pov", "mascot"] = Field(
        description="How the persona appears: voice only, hands, first-person view, or mascot."
    )
    visual_signature: str = Field(
        description="Recurring visual cue that makes posts instantly recognisable."
    )
    narration_style: str = Field(description="How the voice-over narrates content.")
    voice: VoiceProfile = Field(description="Voice used for narration.")


class FacelessModule(BaseModel):
    """A persona with no on-screen presence; content is carried by templates."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["faceless"] = Field(
        description="Archetype discriminator; must equal core.archetype."
    )
    visual_style: str = Field(
        description="Consistent visual style for all posts, e.g. palette and composition."
    )
    format_templates: tuple[str, ...] = Field(
        min_length=1,
        description="Reusable post formats, e.g. 'recipe card carousel'; at least one.",
    )
    voice: VoiceProfile | None = Field(
        default=None,
        description="Optional voice-over; null for text or music-only content.",
    )


ArchetypeModule = Annotated[
    EmbodiedModule | PartialModule | FacelessModule,
    Field(discriminator="kind"),
]
