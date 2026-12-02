"""Archetype-specific persona modules, discriminated on `kind`."""

from pathlib import PurePosixPath
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from genai_social.agents.schemas.overlay import OverlayTemplate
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


FICTIONAL_CHARACTER = (
    "fictional character, original design, must not resemble any real person or animal"
)
"""In every prompt that generates an animal or non-human character (embodied personas
with another character_kind, and mascots), where FICTIONAL_PERSON doesn't fit
(docs/decisions/0021-overlays-in-code.md, which amends ADR 0014)."""

CharacterKind = Literal["human", "animal", "non_human"]


class EmbodiedModule(BaseModel):
    """A persona with a recurring, visible character."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["embodied"] = Field(
        description="Archetype discriminator; must equal core.archetype."
    )
    character_kind: CharacterKind = Field(
        default="human",
        description="A person, an animal or another character; sets the prompt safeguard.",
    )
    """Humans get FICTIONAL_PERSON in their prompts; animals and other characters get
    FICTIONAL_CHARACTER (ADR 0021)."""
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
    render_mode: Literal["generate", "code_maps"] = Field(
        default="generate",
        description="'generate' uses a video model; 'code_maps' draws maps in code.",
    )
    """code_maps: maps and animations are drawn from Natural Earth data, with a spoken
    voice-over and no video model call (ADR 0021)."""
    overlay_template: OverlayTemplate | None = Field(
        default=None,
        description="Where and how on-screen text is drawn, in code. Null: none.",
    )
    """Titles, labels, step numbers, the source line and signature elements."""
    style_reference_images: tuple[ReferenceImage, ...] = Field(
        default=(),
        max_length=3,
        description="Up to 3 images under assets/personas/<handle>/ that show its style.",
    )
    """Palette, composition and texture to match, never to copy. Used for images."""


ArchetypeModule = Annotated[
    EmbodiedModule | PartialModule | FacelessModule,
    Field(discriminator="kind"),
]
