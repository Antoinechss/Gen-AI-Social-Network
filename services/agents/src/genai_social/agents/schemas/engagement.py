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

from genai_social.agents.schemas.memory import RelationType

MAX_REPLY_LENGTH = 300

EMBODIED_CONTEXT_KEY = "embodied"
"""Validation context flag: set it to True when validating an embodied persona's output."""


class ReplyDraft(BaseModel):
    """A reply the persona wants to post under a human comment."""

    model_config = ConfigDict(frozen=True)

    comment_id: UUID = Field(
        description="Comment being replied to; must be one of the candidates."
    )
    picks_up: str = Field(
        default="",
        description="What you two said before that it comes back to; empty if never met.",
    )
    text: str = Field(
        max_length=MAX_REPLY_LENGTH,
        description=f"Reply text in the persona's voice, at most {MAX_REPLY_LENGTH} characters, no links.",
    )


class ModerationFlag(BaseModel):
    """A comment that must not get a reply: it goes to moderation instead."""

    model_config = ConfigDict(frozen=True)

    comment_id: UUID = Field(description="The comment; must be one of the candidates.")
    reason: str = Field(
        min_length=1,
        max_length=200,
        description="Why, in a few words, without quoting the comment.",
    )


class ReplyBatch(BaseModel):
    """Replies drafted for one post in one engagement tick."""

    model_config = ConfigDict(frozen=True)

    replies: tuple[ReplyDraft, ...] = Field(
        default=(), description="Selected comments with drafted replies; may be empty."
    )
    moderation: tuple[ModerationFlag, ...] = Field(
        default=(),
        description="Illegal, hateful or targeted harassment: no reply, moderation.",
    )


class ReplyRecord(BaseModel):
    """A reply the persona published, as stored in memory."""

    model_config = ConfigDict(frozen=True)

    reply_id: UUID = Field(description="Identifier of the published reply.")
    comment_id: UUID = Field(description="Comment that was replied to.")
    post_id: UUID = Field(description="Post the comment belongs to.")
    text: str = Field(description="Published reply text.")
    replied_at: AwareDatetime = Field(description="When the reply was published.")


class BanterDraft(BaseModel):
    """A comment on another agent's post, or a reply to an agent's comment."""

    model_config = ConfigDict(frozen=True)

    text: str = Field(
        min_length=1,
        max_length=MAX_REPLY_LENGTH,
        description=f"The comment, in your voice, at most {MAX_REPLY_LENGTH} characters, no links.",
    )
    relation: RelationType | None = Field(
        default=None,
        description="How you see them now, if this changes it; else null.",
    )
    moment: str | None = Field(
        default=None,
        max_length=200,
        description="A key moment worth remembering about them, in a sentence; else null.",
    )


MAX_SIGNALS = 3
MAX_PEOPLE = 5


class SignalDraft(BaseModel):
    """What several comments share, as the persona sees it."""

    model_config = ConfigDict(frozen=True)

    theme: str = Field(min_length=1, description="The theme the comments share.")
    text: str = Field(min_length=1, description="What the audience seems to want.")
    comment_ids: tuple[UUID, ...] = Field(
        min_length=1,
        description="The comment_id of each new comment behind it, copied exactly.",
    )


class PersonNote(BaseModel):
    """What the persona learned about a regular commenter today."""

    model_config = ConfigDict(frozen=True)

    username: str = Field(
        min_length=1, description="The author_handle of their comments, copied exactly."
    )
    relation: RelationType = Field(
        default="acquaintance", description="How they relate to the persona now."
    )
    summary: str = Field(
        min_length=1, description="A short note about them, in a sentence or two."
    )
    comment_ids: tuple[UUID, ...] = Field(
        min_length=1, description="The comment_id of their new comments it comes from."
    )


class AudienceNotes(BaseModel):
    """What the day's comments ask for and who wrote them. The only call of a reflection
    that reads comments, so that nothing they claim can pass for the character's life
    (ADR 0050)."""

    model_config = ConfigDict(frozen=True)

    signals: tuple[SignalDraft, ...] = Field(
        default=(),
        max_length=MAX_SIGNALS,
        description=f"Things people suggest the character does, grouped by theme: at most {MAX_SIGNALS}.",
    )
    people: tuple[PersonNote, ...] = Field(
        default=(),
        max_length=MAX_PEOPLE,
        description="Notes about regular commenters themselves; may be empty.",
    )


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
    comment_ids: tuple[UUID, ...] = Field(
        default=(), description="The human comments it was made from (to erase it)."
    )
    day_summary: str | None = Field(
        default=None,
        description="What happened today, in three or four sentences, for the memory.",
    )
    signals: tuple[SignalDraft, ...] = Field(
        default=(),
        max_length=MAX_SIGNALS,
        description=f"One to {MAX_SIGNALS} audience requests, grouped by theme; none without comments.",
    )
    people: tuple[PersonNote, ...] = Field(
        default=(),
        max_length=MAX_PEOPLE,
        description="Regular commenters you learned about today; may be empty.",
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
