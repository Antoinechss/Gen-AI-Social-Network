"""What the video provider accepts, from config/media.toml.

Config path: $GENAI_MEDIA_LIMITS, else services/agents/config/media.toml.
"""

import math
import os
import tomllib
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Not llm_models.SERVICE_ROOT: that module imports this one, through the ports.
DEFAULT_LIMITS_PATH = Path(__file__).resolve().parents[3] / "config" / "media.toml"


class VideoLimits(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: str
    min_duration_s: float = Field(gt=0)
    max_duration_s: float = Field(gt=0)
    default_duration_s: float = Field(gt=0)
    words_per_second: float = Field(gt=0)
    max_visual_chars: int = Field(default=1200, gt=0)
    """For the visual prompts of images too."""

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if not self.min_duration_s <= self.default_duration_s <= self.max_duration_s:
            raise ValueError("expected min <= default <= max duration")
        return self

    def allows(self, duration_s: float) -> bool:
        return self.min_duration_s <= duration_s <= self.max_duration_s

    def max_words(self, duration_s: float) -> int:
        """How many spoken words fit in a video of this length."""
        return math.floor(duration_s * self.words_per_second)


def load_video_limits(path: Path | None = None) -> VideoLimits:
    path = path or Path(os.environ.get("GENAI_MEDIA_LIMITS", DEFAULT_LIMITS_PATH))
    with path.open("rb") as file:
        return VideoLimits.model_validate(tomllib.load(file)["video"])
