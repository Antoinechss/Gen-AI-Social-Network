"""config/vision.toml. $GENAI_VISION_CONFIG replaces it."""

import os
import tomllib
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from genai_social.agents.llm_models import SERVICE_ROOT

DEFAULT_PATH = SERVICE_ROOT / "config" / "vision.toml"


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Transcription(_Strict):
    model: str = Field(pattern=r"^fal/.+")


class VisionConfig(_Strict):
    transcription: Transcription


def load_vision_config(path: Path | None = None) -> VisionConfig:
    path = path or Path(os.environ.get("GENAI_VISION_CONFIG", DEFAULT_PATH))
    with path.open("rb") as file:
        return VisionConfig.model_validate(tomllib.load(file))
