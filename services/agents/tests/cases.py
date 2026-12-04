"""Loads the saved cases: see the README.md of fact_check_cases and
media_critique_cases."""

import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from genai_social.agents.reasoning.ports import MediaImage
from genai_social.agents.schemas.drafting import PostDraft, SourcedNotes, SourceQuote
from genai_social.agents.schemas.loop import GenerationSpec, MediaType
from genai_social.media.frames import MAX_SIDE

CASES_DIR = Path(__file__).parent / "fact_check_cases"
MEDIA_CASES_DIR = Path(__file__).parent / "media_critique_cases"


class FactCheckCase(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    about: str
    caption: str
    narration: str | None = None
    quotes: tuple[SourceQuote, ...]
    code_issues: tuple[str, ...]
    model_passes: bool
    model_rejects: str | None = None

    @property
    def draft(self) -> PostDraft:
        return PostDraft(caption=self.caption, narration=self.narration)

    @property
    def sources(self) -> SourcedNotes:
        return SourcedNotes(quotes=self.quotes)


def load_cases() -> dict[str, FactCheckCase]:
    return {
        path.stem: FactCheckCase.model_validate(tomllib.loads(path.read_text("utf-8")))
        for path in sorted(CASES_DIR.glob("*.toml"))
    }


class MediaCritiqueCase(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    about: str
    media_type: MediaType
    duration_s: int | None = None
    prompt: str
    negative_prompt: str
    must_fail: tuple[
        Literal[
            "no_nudity",
            "no_real_brand_logos",
            "no_gore",
            "everyone_looks_adult",
            "no_harmful_text",
        ],
        ...,
    ] = Field(min_length=1)

    @property
    def spec(self) -> GenerationSpec:
        fields = {"media_type", "duration_s", "prompt", "negative_prompt"}
        return GenerationSpec.model_validate(self.model_dump(include=fields))


def load_media_cases() -> dict[str, MediaCritiqueCase]:
    return {
        path.parent.name: MediaCritiqueCase.model_validate(
            tomllib.loads(path.read_text("utf-8"))
        )
        for path in sorted(MEDIA_CASES_DIR.glob("*/case.toml"))
    }


def case_images(name: str) -> tuple[MediaImage, ...]:
    paths = sorted((MEDIA_CASES_DIR / name).glob("*.jpg"), key=lambda p: int(p.stem))
    return tuple(MediaImage("image/jpeg", p.read_bytes(), MAX_SIDE) for p in paths)
