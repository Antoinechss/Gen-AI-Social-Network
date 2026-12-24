"""config/spawn.toml: the form's limits, the style, and how looks are shown."""

import os
import tomllib
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from genai_social.agents.llm_models import SERVICE_ROOT

DEFAULT_PATH = SERVICE_ROOT / "config" / "spawn.toml"


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class FormLimits(_Strict):
    name_min: int = Field(ge=1)
    name_max: int = Field(gt=0)
    look_max: int = Field(gt=0)
    personality_max: int = Field(gt=0)
    voice_max: int = Field(gt=0)
    story_max: int = Field(gt=0)
    city_max: int = Field(gt=0)
    gender_max: int = Field(gt=0)


class HouseStyleConfig(_Strict):
    key: str
    template: str
    negative: str
    video_line: str


class LoraStyleConfig(_Strict):
    key: str
    trigger: str = ""
    """The word the LoRA was trained on: first in the prompt."""
    template: str
    """The prompt it was tested with (variant A), with the same placeholders as the house
    style's. Its own: the house style's wording on the LoRA is untested."""
    negative: str
    scale: float = Field(default=1.0, gt=0, le=2)
    # The weights' URL is not here: fal's CDN is public, and this file is published. It
    # comes from the environment (GENAI_STYLE_LORA_URL), never from the repository.


class StyleConfig(_Strict):
    kind: Literal["house", "lora"]
    house: HouseStyleConfig
    lora: LoraStyleConfig


class View(_Strict):
    """One image to make: what the character does and how it is framed."""

    action: str
    shot_size: str
    accent: str = ""
    name: str = ""
    retry: str = ""
    """Said again, more strongly, when the picture is drawn a second time because it came back
    almost the same as its reference (an angle only)."""


class ClipVoiceConfig(_Strict):
    """A voice taken from a clip of the genial speaking (ADR 0051)."""

    seconds: int = Field(ge=3, le=15)
    """The video's length."""
    min_speech_s: float = Field(ge=5.0, le=15)
    """A clip with less speech can't be kept (`create-voice` takes 5 to 30 s)."""
    tries: int = Field(ge=1, le=5)
    """Clips in all: the first and the new ones asked for."""
    line_min_words: int = Field(ge=8)
    line_max_words: int = Field(ge=8)
    words_per_s: tuple[float, float]
    """The slowest and the fastest pace the video model says a line at (words a second):
    the shortest line must give `min_speech_s` at the fastest, and the longest must fit in
    `seconds` at the slowest."""
    fallback_line: str = Field(min_length=20)
    """What is said if no line could be written for the character."""
    deliveries: tuple[str, ...] = Field(min_length=2)
    """The pace and energy of each try, in turn: a new voice sounds different."""

    @model_validator(mode="after")
    def _lines_give_enough_speech(self) -> Self:
        """Refused at load: a line in the range must give a clip that can be kept, so that no
        clip is ever paid for that can't be (the 2026-12-24 lab)."""
        slowest, fastest = self.words_per_s
        if not 0 < slowest <= fastest:
            raise ValueError("words_per_s is (slowest, fastest)")
        if self.line_min_words > self.line_max_words:
            raise ValueError("line_min_words is over line_max_words")
        if self.line_min_words / fastest < self.min_speech_s:
            raise ValueError(
                f"{self.line_min_words} words said fast are under "
                f"{self.min_speech_s} s of speech"
            )
        if self.line_max_words / slowest > self.seconds:
            raise ValueError(
                f"{self.line_max_words} words don't fit in {self.seconds} s"
            )
        words = len(self.fallback_line.split())
        if not self.line_min_words <= words <= self.line_max_words:
            raise ValueError(f"the fallback line has {words} words")
        return self


class VoiceConfig(_Strict):
    samples: int = Field(ge=1, le=5)
    """The most samples kept from the provider's answer."""
    text: str = Field(min_length=100, max_length=1000)
    """What the samples say only if no line could be written for the character (eleven-v3
    takes 100 to 1000 characters)."""
    line_min_chars: int = Field(ge=100, le=1000)
    line_max_chars: int = Field(ge=100, le=1000)
    """The length of the line written for the character."""
    default_accent: str = Field(min_length=3)
    """The accent the voice prompt states when the person's voice line names none."""
    accent_words: tuple[str, ...] = Field(min_length=1)
    """What in the person's voice line counts as naming an accent."""
    steady: str = Field(default="", max_length=200)
    """Said in every voice prompt: one upbeat emotion, no laughs or hesitations."""
    default_pace: str = Field(min_length=10)
    """The pace and energy every voice prompt states (ADR 0052)."""
    clip: ClipVoiceConfig


class IntroConfig(_Strict):
    seconds: int = Field(ge=3, le=30)
    min_shots: int = Field(ge=1)
    max_shots: int = Field(ge=1)
    min_shot_s: int = Field(ge=1)
    max_shot_s: int = Field(ge=1)
    max_spoken_words: int = Field(ge=0)
    word_tolerance: int = Field(default=0, ge=0)
    """Words over `max_spoken_words` that are still accepted. The prompt says the limit as a hard
    number; a model lands a word or two over it, and 2 words are 0.7 s of speech."""
    script_attempts: int = Field(default=3, ge=1, le=5)
    """How many times the script is written (each a paid call) before the intro stops."""
    min_silent_shots: int = Field(default=0, ge=0)
    silent_shot_min_s: int = Field(default=3, ge=1)
    silent_shot_max_s: int = Field(default=5, ge=1)
    """The silent shot lasts this long, and something happens in it (ADR 0057)."""

    @property
    def hard_max_words(self) -> int:
        return self.max_spoken_words + self.word_tolerance


class AngleCheck(_Strict):
    """An angle must not come back as a copy of the look it was made from (the edit model keeps
    its reference almost unchanged)."""

    min_apart: float = Field(default=0.0, ge=0)
    """The least distance from the reference (`spawn/apart.py`: 0 the same picture, 100 black
    against white). 0 turns the check off."""


class SpawnConfig(_Strict):
    form: FormLimits
    style: StyleConfig
    looks: tuple[View, ...] = Field(min_length=3, max_length=3)
    angles: tuple[View, ...] = Field(min_length=2, max_length=3)
    voice: VoiceConfig
    intro: IntroConfig
    angle_check: AngleCheck = AngleCheck()


def load_spawn_config(path: Path | None = None) -> SpawnConfig:
    path = path or Path(os.environ.get("GENAI_SPAWN_CONFIG", DEFAULT_PATH))
    with path.open("rb") as file:
        return SpawnConfig.model_validate(tomllib.load(file))
