"""Building blocks shared by several persona archetypes."""

from pathlib import PurePosixPath
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

ASSETS_ROOT = PurePosixPath("assets/personas")


def asset_handle(path: str) -> str | None:
    """The <handle> of assets/personas/<handle>/...; None for any other path."""
    parts = PurePosixPath(path).parts
    depth = len(ASSETS_ROOT.parts)
    if (
        PurePosixPath(path).is_absolute()
        or ".." in parts
        or len(parts) < depth + 2
        or parts[:depth] != ASSETS_ROOT.parts
    ):
        return None
    return parts[depth]


def _check_voice_clip(path: str) -> str:
    if asset_handle(path) is None:
        raise ValueError(
            f"voice clip must be a relative path under {ASSETS_ROOT}/<handle>/, "
            f"got {path!r}"
        )
    return path


class VoiceProfile(BaseModel):
    """Synthetic voice used for narration and spoken content."""

    model_config = ConfigDict(frozen=True)

    voice_id: str = Field(
        description="Identifier of the synthetic voice in the TTS provider."
    )
    voice_description: str = Field(
        description="How the voice sounds, e.g. 'bright, friendly, slight rasp'."
    )
    speaking_pace: Literal["slow", "medium", "fast"] = Field(
        description="Default speaking speed."
    )
    clip: Annotated[str, AfterValidator(_check_voice_clip)] | None = Field(
        default=None,
        description="Our 5-30 s mp3 or wav of the voice, under assets/personas/<handle>/.",
    )
    """Media providers' own voice ids are only a cache, made again from this file."""


class KnowledgeConfig(BaseModel):
    """Grounding for personas whose content_mode is "knowledge"."""

    model_config = ConfigDict(frozen=True)

    knowledge_sources: tuple[str, ...] = Field(
        min_length=1,
        description="Domains the persona can research, e.g. 'nasa.gov'; at least one.",
    )
    """Checked when fetching, not here: recorded runs have personas whose sources are
    only names, and must still decode. Those can't be fetched."""
    fact_check: bool = Field(
        default=True,
        description="Fact-check claims against sources before posting; must be true.",
    )


DifferenceKind = Literal["identity", "past", "change", "habit", "new", "none"]
"""How a text differs from a fact. Only the first two are contradictions (ADR 0067): a life
where things happen changes, and people do what they never did."""
