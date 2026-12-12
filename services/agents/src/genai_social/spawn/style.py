"""The style step: turns what to show into the prompt of the owner's house style.

It is one pluggable step (ADR 0034): `[style] kind` in config/spawn.toml picks it. The house
style is a prompt; a LoRA, later, is another class with its model and trigger word. Nothing
else in the pipeline knows the style.
"""

from dataclasses import dataclass
from typing import Protocol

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
    image_model: str | None = None
    """A model for new images, if the style needs its own. None: media.toml's."""
    reference_model: str | None = None
    """The same, for images made from a reference image."""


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
        fills = {
            "[accent]": subject.accent or "violet",
            "[character]": subject.character,
            "[action]": subject.action,
            "[setting]": subject.setting,
            "[shot_size]": subject.shot_size,
        }
        prompt = self._config.template
        for name, value in fills.items():
            prompt = prompt.replace(name, value)
        return StyledPrompt(prompt=prompt, negative=self._config.negative)

    def video_line(self) -> str:
        return self._config.video_line


class LoraStyle:
    """A style LoRA: its trigger word in front of the same description, and its model.
    Refuses until the config has both. The endpoint has to take the same request as the
    image models in media.toml (or the media client needs a new request builder): that
    is the work of the PR that brings the LoRA."""

    def __init__(self, config: LoraStyleConfig, house: HouseStyleConfig) -> None:
        if not (config.model and config.trigger):
            raise StyleNotReady(
                "style kind 'lora' needs a model and a trigger in [style.lora] of "
                "config/spawn.toml"
            )
        self._config = config
        self._house = house
        self.key = config.key

    def image(self, subject: Subject) -> StyledPrompt:
        base = HouseStyle(self._house).image(subject)
        return StyledPrompt(
            prompt=f"{self._config.trigger}, {base.prompt}",
            negative=base.negative,
            image_model=self._config.model,
            reference_model=self._config.reference_model or self._config.model,
        )

    def video_line(self) -> str:
        return f"{self._config.trigger}, {self._house.video_line}"


def load_style(config: SpawnConfig) -> StyleStep:
    if config.style.kind == "lora":
        return LoraStyle(config.style.lora, config.style.house)
    return HouseStyle(config.style.house)
