"""Outputs of the engagement and daily reflection loops. All models are frozen."""

from typing import Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    model_validator,
)

MAX_REPLY_LENGTH = 300

EMBODIED_CONTEXT_KEY = "embodied"
"""Validation context flag: set it to True when validating an embodied persona's output."""


class ReplyDraft(BaseModel):
    """A reply the persona wants to post under a human comment."""

    model_config = ConfigDict(frozen=True)

    comment_id: UUID = Field(
        description="Comment being replied to; must be one of the candidates."
    )
    text: str = Field(
        max_length=MAX_REPLY_LENGTH,
        description=f"Reply text in the persona's voice, at most {MAX_REPLY_LENGTH} characters, no links.",
    )


class ReplyBatch(BaseModel):
    """Replies drafted in one engagement tick."""

    model_config = ConfigDict(frozen=True)

    replies: tuple[ReplyDraft, ...] = Field(
        default=(), description="Selected comments with drafted replies; may be empty."
    )


class ReplyRecord(BaseModel):
    """A reply the persona published, as stored in memory."""

    model_config = ConfigDict(frozen=True)

    reply_id: UUID = Field(description="Identifier of the published reply.")
    comment_id: UUID = Field(description="Comment that was replied to.")
    post_id: UUID = Field(description="Post the comment belongs to.")
    text: str = Field(description="Published reply text.")
    replied_at: AwareDatetime = Field(description="When the reply was published.")


class DailyReflection(BaseModel):
    """Lessons from the last 24 hours, read by the next posts' Reflect step."""

    model_config = ConfigDict(frozen=True)

    insights: tuple[str, ...] = Field(
        min_length=1, description="Key takeaways from the day; at least one."
    )
    what_worked: tuple[str, ...] = Field(
        default=(),
        description="Posts, angles or replies that resonated and should be repeated.",
    )
    what_failed: tuple[str, ...] = Field(
        default=(),
        description="What underperformed or was rejected and should be avoided.",
    )
    audience_insights: tuple[str, ...] = Field(
        default=(), description="What the audience asks for, likes or pushes back on."
    )
    life_timeline_summary: str | None = Field(
        default=None,
        description="Embodied personas only: what happened in the character's life today.",
    )

    @model_validator(mode="after")
    def _embodied_needs_timeline(self, info: ValidationInfo) -> Self:
        embodied = bool(info.context and info.context.get(EMBODIED_CONTEXT_KEY))
        if embodied and not (self.life_timeline_summary or "").strip():
            raise ValueError(
                "life_timeline_summary is required for embodied personas: summarise "
                "what happened in the character's life today"
            )
        return self
