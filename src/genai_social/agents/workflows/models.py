"""Payloads that cross the Temporal boundary (serialised by the pydantic converter)."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict

from genai_social.agents.reasoning.context import (
    Drop,
    PipelineContext,
    Rewind,
    StepName,
    need,
)
from genai_social.agents.schemas.loop import PublishRequest
from genai_social.agents.schemas.persona import Persona


class StepOutcome(BaseModel):
    """Result of a step activity. Rewind/Drop can't cross the boundary as exceptions
    (they'd be treated as activity failures), so they travel as data and are
    re-raised in the workflow by `unwrap`."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["continue", "rewind", "drop"]
    ctx: PipelineContext
    rewind_to: StepName | None = None
    reason: str | None = None

    @classmethod
    def from_rewind(cls, rewind: Rewind) -> Self:
        return cls(
            kind="rewind", ctx=rewind.ctx, rewind_to=rewind.to, reason=rewind.reason
        )

    @classmethod
    def from_drop(cls, drop: Drop) -> Self:
        return cls(kind="drop", ctx=drop.ctx, reason=drop.reason)

    def unwrap(self) -> PipelineContext:
        match self.kind:
            case "continue":
                return self.ctx
            case "rewind":
                raise Rewind(
                    need(self.rewind_to, "rewind_to"), self.reason or "", self.ctx
                )
            case "drop":
                raise Drop(self.reason or "", self.ctx)


class ReviewDecision(BaseModel):
    """Payload of the `review` signal sent by an admin."""

    model_config = ConfigDict(frozen=True)

    decision: Literal["approved", "rejected"]
    reason: str | None = None


class ReviewInput(BaseModel):
    """Input of the on_post_approved / on_post_rejected activities."""

    model_config = ConfigDict(frozen=True)

    persona: Persona
    request: PublishRequest
    reason: str | None = None


class PostStatus(BaseModel):
    """Answer to the `status` query, and the workflow's final result."""

    model_config = ConfigDict(frozen=True)

    step: str | None = None
    retries: int = 0
    outcome: Literal[
        "running", "awaiting_review", "approved", "rejected", "dropped", "failed"
    ] = "running"
    reason: str | None = None
