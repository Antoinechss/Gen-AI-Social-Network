"""The style step: turns what to show into the prompt of the owner's house style.

It is one pluggable step (ADR 0034): `[style] kind` in config/spawn.toml picks it. The house
style is a prompt; a LoRA, later, is another class with its model and trigger word. Nothing
else in the pipeline knows the style.
"""

import re
from dataclasses import dataclass
from typing import Protocol

from genai_social.media.config import LoraWeight
from genai_social.spawn.config import (
    HouseStyleConfig,
    LoraStyleConfig,
    SpawnConfig,
)


class StyleNotReady(RuntimeError):
    """The configured style can't be used yet."""


@dataclass(frozen=True)
class Subject:
    """What a picture shows."""

    character: str
    """Who: the visual description, without the style."""
    action: str
    setting: str
    shot_size: str
    accent: str = ""


@dataclass(frozen=True)
class StyledPrompt:
    prompt: str
    negative: str
    lora: LoraWeight | None = None
    """A style LoRA to make the image with: the media client then uses media.toml's LoRA
    endpoints (image_lora, image_lora_with_references)."""


class StyleStep(Protocol):
    key: str
    """Recorded with the persona (`style_key`), so a look can be traced to its style."""

    def image(self, subject: Subject) -> StyledPrompt: ...

    def video_line(self) -> str:
        """A short line that sets the style of a video, whose prompts are tiny."""
        ...


class HouseStyle:
    def __init__(self, config: HouseStyleConfig) -> None:
        self._config = config
        self.key = config.key

    def image(self, subject: Subject) -> StyledPrompt:
        return StyledPrompt(
            prompt=fill(self._config.template, subject), negative=self._config.negative
        )

    def video_line(self) -> str:
        return self._config.video_line


def fill(template: str, subject: Subject) -> str:
    fills = {
        "[accent]": subject.accent or "violet",
        "[character]": subject.character,
        "[action]": subject.action,
        "[setting]": subject.setting,
        "[shot_size]": subject.shot_size,
    }
    prompt = template
    for name, value in fills.items():
        # A clause that ends with a full stop (a character description) must not leave
        # ".," in the middle of the prompt.
        prompt = prompt.replace(name, value.strip().rstrip("."))
    # A clause left empty (a scene has no character, a post no shot size) leaves no ", ,".
    prompt = re.sub(r"(\s*,){2,}", ",", prompt).replace(" ,", ",")
    return re.sub(r",\s*\.", ".", prompt).strip().lstrip(",").strip()


class LoraStyle:
    """The owner's style LoRA: its trigger word, then its own template (the one it was
    tested with), its own negative, and its weights. Refuses until it has the trigger and
    the weights' URL, which comes from the environment (never from the repository). Its
    endpoints are media.toml's (FLUX 3 Klein), with their own request (media/fal.py). The
    LoRA only works on those: a video, made by Kling, gets the house line."""

    def __init__(
        self, config: LoraStyleConfig, house: HouseStyleConfig, weights_url: str
    ) -> None:
        if not config.trigger:
            raise StyleNotReady(
                "[style.lora] of config/spawn.toml needs its trigger word"
            )
        if not weights_url:
            raise StyleNotReady(
                "style kind 'lora' needs the weights' URL in GENAI_STYLE_LORA_URL"
            )
        if not weights_url.startswith("https://"):
            raise StyleNotReady("GENAI_STYLE_LORA_URL must be an https URL")
        self._config = config
        self._house = house
        self._weights_url = weights_url
        self.key = config.key

    def image(self, subject: Subject) -> StyledPrompt:
        return StyledPrompt(
            prompt=f"{self._config.trigger}, {fill(self._config.template, subject)}",
            negative=self._config.negative,
            lora=LoraWeight(self._weights_url, self._config.scale),
        )

    def video_line(self) -> str:
        return self._house.video_line


def load_style(config: SpawnConfig, weights_url: str = "") -> StyleStep:
    """`weights_url`: the LoRA's, from GENAI_STYLE_LORA_URL (Settings.style_lora)."""
    if config.style.kind == "lora":
        return LoraStyle(config.style.lora, config.style.house, weights_url)
    return HouseStyle(config.style.house)
