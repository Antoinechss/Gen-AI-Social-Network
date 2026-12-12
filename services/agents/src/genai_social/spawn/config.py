"""config/spawn.toml: the form's limits, the style, and how looks are shown."""

import os
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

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
    weights_url: str = ""
    """Where fal hosts the trained LoRA (https)."""
    scale: float = Field(default=1.0, gt=0, le=2)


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


class Backdrop(_Strict):
    looks: str
    angles: str


class VoiceConfig(_Strict):
    samples: int = Field(ge=1, le=5)
    """The most samples kept from the provider's answer."""
    text: str = Field(min_length=100, max_length=1000)
    """What every sample says (eleven-v3 takes 100 to 1000 characters)."""


class IntroConfig(_Strict):
    seconds: int = Field(ge=3, le=30)
    min_shots: int = Field(ge=1)
    max_shots: int = Field(ge=1)
    min_shot_s: int = Field(ge=1)
    max_shot_s: int = Field(ge=1)
    max_spoken_words: int = Field(ge=0)


class SpawnConfig(_Strict):
    form: FormLimits
    style: StyleConfig
    looks: tuple[View, ...] = Field(min_length=3, max_length=3)
    angles: tuple[View, ...] = Field(min_length=2, max_length=3)
    backdrop: Backdrop
    voice: VoiceConfig
    intro: IntroConfig


def load_spawn_config(path: Path | None = None) -> SpawnConfig:
    path = path or Path(os.environ.get("GENAI_SPAWN_CONFIG", DEFAULT_PATH))
    with path.open("rb") as file:
        return SpawnConfig.model_validate(tomllib.load(file))
