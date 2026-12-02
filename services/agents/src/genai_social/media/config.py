"""How media is generated: model ids and limits, from config/media.toml."""

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from genai_social.agents.media_limits import DEFAULT_LIMITS_PATH

ProviderName = Literal["fal", "replicate"]


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class GenerationConfig(_Strict):
    poll_interval_s: float = Field(gt=0)
    job_timeout_s: float = Field(gt=0)
    frames: int = Field(ge=4, le=6)
    video_short_side: int = Field(gt=0)
    max_file_mb: int = Field(gt=0)


class ProviderConfig(_Strict):
    """Model ids are the provider's own. None: it can't do that."""

    video: str
    video_with_references: str
    image: str | None = None
    image_with_references: str | None = None
    voice: str | None = None
    tts: str | None = None
    """A text-to-speech model that clones the voice from our recording of it. None: no
    persona narrates through it. See config/media.toml."""
    max_prompt_chars: int = Field(gt=0)
    output_hosts: tuple[str, ...] = Field(min_length=1)
    video_aspect_ratios: Mapping[str, str]
    """Ours -> the provider's."""
    image_aspect_ratios: Mapping[str, str] = Field(default_factory=dict)


@dataclass(frozen=True)
class MediaConfig:
    generation: GenerationConfig
    provider: ProviderConfig


def load_media_config(provider: ProviderName, path: Path | None = None) -> MediaConfig:
    path = path or Path(os.environ.get("GENAI_MEDIA_LIMITS", DEFAULT_LIMITS_PATH))
    with path.open("rb") as file:
        data = tomllib.load(file)
    return MediaConfig(
        generation=GenerationConfig.model_validate(data["generation"]),
        provider=ProviderConfig.model_validate(data["providers"][provider]),
    )
