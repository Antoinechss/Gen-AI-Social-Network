"""fal's input schema of `kling/v4/reference-to-video`, read from its queue OpenAPI document on
2026-12-26 (https://fal.ai/api/openapi/queue/openapi.json?endpoint_id=kling/v4/reference-to-video).

The limits only its descriptions state are enforced too, since fal enforces them: an element's
`reference_image_urls` holds 1 to 3 views (2026-12-26: every post with a named side character
was refused with HTTP 422 for an element without any), at most 3 voices, and the video lasts
what its shots add up to."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class KlingV4Element(_Strict):
    frontal_image_url: str | None = None
    reference_image_urls: list[str] | None = Field(default=None, max_length=3)
    video_url: str | None = None
    voice_id: str | None = None

    @model_validator(mode="after")
    def _views(self) -> Self:
        if self.video_url is None:
            if not self.frontal_image_url:
                raise ValueError("an image element needs its frontal_image_url")
            if not 1 <= len(self.reference_image_urls or []) <= 3:
                raise ValueError("reference_image_urls takes 1 to 3 more views")
        return self


class KlingV4Shot(_Strict):
    prompt: str = Field(min_length=1, max_length=512)
    duration: int = Field(default=5, ge=1, le=30, strict=True)


class V4ReferenceToVideoInput(_Strict):
    prompt: str | None = Field(default=None, max_length=26000)
    multi_prompt: list[KlingV4Shot] | None = Field(default=None, min_length=1)
    duration: int = Field(default=5, ge=3, le=30, strict=True)
    start_image_url: str | None = None
    middle_image_urls: list[str] | None = Field(default=None, max_length=8)
    end_image_url: str | None = None
    image_urls: list[str] | None = Field(default=None, max_length=10)
    video_urls: list[str] | None = Field(default=None, max_length=5)
    elements: list[KlingV4Element] | None = Field(default=None, max_length=7)
    voice_ids: list[str] | None = Field(default=None, max_length=3)
    keep_audio: bool = False
    resolution: Literal["720p", "1080p", "4k"] = "1080p"
    hdr: bool = False
    aspect_ratio: Literal["auto", "16:9", "9:16", "1:1", "4:3", "3:4", "21:9"] = "16:9"

    @model_validator(mode="after")
    def _together(self) -> Self:
        if not (self.prompt or self.multi_prompt):
            raise ValueError("either prompt or multi_prompt must be provided")
        if (
            self.multi_prompt
            and sum(s.duration for s in self.multi_prompt) != self.duration
        ):
            raise ValueError("the video lasts what its shots add up to")
        voiced = [e for e in self.elements or [] if e.voice_id]
        if len(voiced) > 3 or len(voiced) + len(self.voice_ids or []) > 3:
            raise ValueError("at most 3 voices, those of the elements included")
        if self.keep_audio and (voiced or self.voice_ids):
            raise ValueError("keep_audio can't be combined with voices")
        return self
