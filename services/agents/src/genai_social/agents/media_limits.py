"""What the video provider accepts, from config/media.toml.

Config path: $GENAI_MEDIA_LIMITS, else services/agents/config/media.toml.
"""

import math
import os
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Not llm_models.SERVICE_ROOT: that module imports this one, through the ports.
DEFAULT_LIMITS_PATH = Path(__file__).resolve().parents[3] / "config" / "media.toml"


PROVIDER_CHARS = 200
"""Room for what media clients add (references, "Avoid:"...) and the audio line."""
NARRATION_CHARS = 500
"""Room for the narration when checking a persona, before it's written."""


class VideoLimits(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: str
    min_duration_s: float = Field(gt=0)
    max_duration_s: float = Field(gt=0)
    default_duration_s: float = Field(gt=0)
    words_per_second: float = Field(gt=0)
    speech_share_max: float = Field(default=0.6, gt=0, le=1)
    """The most of a video that is speech (ADR 0046): music runs under every video."""
    speech_share_min: float = Field(default=0, ge=0, le=1)
    """The least of a spoken video that is speech: a post's monologue runs to its end
    (ADR 0079). 0: no least."""
    spoken_words_per_second: float = Field(default=2.7, gt=0)
    """How fast a model really speaks: what the speech's length is estimated at."""
    min_silent_shots: int = Field(default=1, ge=0)
    """Shots with no speech at all: the music alone, with a small swell."""
    silent_shot_min_s: int = Field(default=3, ge=1)
    silent_shot_max_s: int = Field(default=5, ge=1)
    """The silent shot lasts this long, and something happens in it (ADR 0057)."""
    max_speech_gap_s: float = Field(default=1.5, gt=0)
    """The longest quiet stretch a spoken video may have, once made (ADR 0079); and none at
    its end."""
    silence_noise_db: float = Field(default=-35, lt=0)
    """Below this, a video's sound counts as quiet."""
    delivery: str = Field(default="", max_length=200)
    """How every spoken line is delivered: a line of its own in each speaking shot's prompt. Empty:
    nothing is said about it."""
    max_visual_chars: int = Field(default=1200, gt=0)
    """For the visual prompts of images too. Less if code adds a lot of text."""
    min_visual_chars: int = Field(default=500, gt=0)
    """Too little to describe the media below this."""
    max_prompt_chars: int = Field(default=2500, gt=0)
    """For the whole prompt: the lowest limit of all providers."""
    min_shots: int = Field(default=3, ge=1)
    max_shots: int = Field(default=5, ge=1)
    min_shot_s: int = Field(default=3, ge=1)
    """A video is cut into shots (Kling's multi_prompt): this many, each this long."""
    max_shot_s: int = Field(default=10, ge=1)
    max_shot_prompt_chars: int = Field(default=120, gt=0)
    """What one shot shows, as a model writes it: its whole prompt is at most 512."""
    max_shared_chars: int = Field(default=100, gt=0)
    """The setting every shot shares, for a video."""

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if not self.min_duration_s <= self.default_duration_s <= self.max_duration_s:
            raise ValueError("expected min <= default <= max duration")
        return self

    def allows(self, duration_s: float) -> bool:
        return self.min_duration_s <= duration_s <= self.max_duration_s

    @property
    def max_added_chars(self) -> int:
        """The most text a persona's look can add to its prompts."""
        reserved = PROVIDER_CHARS + NARRATION_CHARS + self.min_visual_chars
        return self.max_prompt_chars - reserved

    def visual_chars(self, added: int, narration: int) -> int:
        """What's left for the visuals, once the rest of the prompt is counted."""
        left = self.max_prompt_chars - PROVIDER_CHARS - added - narration
        return min(self.max_visual_chars, left)

    def max_words(self, duration_s: float) -> int:
        """How many spoken words fit in a video of this length."""
        return math.floor(duration_s * self.words_per_second)

    def max_spoken_words(self, duration_s: float) -> int:
        """How many words a video of this length may speak, so that speech is at most
        `speech_share_max` of it (ADR 0046)."""
        return math.floor(
            duration_s * self.speech_share_max * self.spoken_words_per_second
        )

    def min_spoken_words(self, duration_s: float) -> int:
        """The fewest words a spoken video of this length says, so that its speech runs to
        the end (ADR 0079)."""
        return math.ceil(
            duration_s * self.speech_share_min * self.spoken_words_per_second
        )

    @property
    def silent_last(self) -> bool:
        """Whether a spoken video ends on a shot with no speech (ADR 0057; not since 0079)."""
        return self.min_silent_shots > 0

    def speech_problems(
        self, words: int, shots: int, silent_shots: int, duration_s: float
    ) -> list[str]:
        """Why a video's speech breaks the rule, or nothing. `shots` is 0 where the shots are not
        known yet (a draft)."""
        problems = []
        most = self.max_spoken_words(duration_s)
        if words > most:
            problems.append(
                f"{words} words are spoken, but speech may fill at most "
                f"{self.speech_share_max:.0%} of {duration_s:g} seconds: {most} words"
            )
        least = self.min_spoken_words(duration_s)
        if 0 < words < least:
            problems.append(
                f"{words} words are spoken, but speech runs to the end of the video: "
                f"at least {least} words in {duration_s:g} seconds"
            )
        if shots and words and not self.silent_last and silent_shots:
            problems.append(
                "every shot speaks: the monologue runs to the end, its last line over "
                "the final shot"
            )
        if shots and words and silent_shots < self.min_silent_shots:
            problems.append(
                f"at least {self.min_silent_shots} shot must have no speech (music only)"
            )
        return problems

    def silent_shot_problems(self, shots: "Sequence[tuple[float, bool]]") -> list[str]:
        """`shots` are (seconds, speaks). With any speech, one silent shot lasts
        `silent_shot_min_s` to `silent_shot_max_s` (ADR 0057): something happens in it while
        the music plays alone."""
        if not any(speaks for _, speaks in shots):
            return []
        lengths = [seconds for seconds, speaks in shots if not speaks]
        if any(self.silent_shot_min_s <= n <= self.silent_shot_max_s for n in lengths):
            return []
        wanted = f"{self.silent_shot_min_s} to {self.silent_shot_max_s} seconds"
        return [f"one shot with no speech must last {wanted} (something happens in it)"]


def load_video_limits(path: Path | None = None) -> VideoLimits:
    path = path or Path(os.environ.get("GENAI_MEDIA_LIMITS", DEFAULT_LIMITS_PATH))
    with path.open("rb") as file:
        return VideoLimits.model_validate(tomllib.load(file)["video"])
