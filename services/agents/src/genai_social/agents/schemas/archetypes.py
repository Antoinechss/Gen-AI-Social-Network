"""The persona's character (ADR 0028: every persona is a human character)."""

from pathlib import PurePosixPath
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from genai_social.agents.schemas.shared import (
    ASSETS_ROOT,
    VoiceProfile,
    asset_handle,
)
from genai_social.agents.schemas.sound import SoundCard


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


def clause(description: str) -> str:
    """A description as a clause of a prompt: no full stop at its end, so that the code that
    adds its own punctuation after it (", fictional person", ". Signature elements") never
    leaves "., " or ".." in the middle of a prompt. A model often ends a line with one."""
    return description.strip().rstrip(".").rstrip()


class EmbodiedModule(BaseModel):
    """A persona with a recurring, visible character."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["embodied"] = Field(
        description="Archetype discriminator; must equal core.archetype."
    )
    art_style: Literal[
        "stylised_3d", "anime", "illustrated", "photoreal", "cartoon"
    ] = Field(description="Rendering style; photoreal is for fictional adults only.")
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
    style_key: str | None = Field(
        default=None,
        description="Visual style key, e.g. 'house-v1'; null for older personas.",
    )
    spoken_style: str | None = Field(
        default=None,
        description="One line on how it speaks, as its creator wrote it; or null.",
    )
    sound: SoundCard | None = Field(
        default=None,
        description="Its music's sound card (ADR 0046); null for older personas.",
    )
