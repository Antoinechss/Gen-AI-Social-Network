"""What the API asks, and what the judge answers."""

from typing import Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_TEXT_CHARS = 1000
"""A comment's longest text; usernames are far shorter."""

Tier = Literal["block", "queue", "publish"]
Category = Literal[
    "sexual_minors", "threat", "self_harm", "private_data", "hate", "harassment"
]


class Verdict(BaseModel):
    """The model's structured answer."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tier: Tier = Field(description="block, queue or publish, as the policy says.")
    categories: tuple[Category, ...] = Field(
        default=(),
        max_length=3,
        description="Which categories apply; none for publish.",
    )
    reason: str = Field(
        default="",
        max_length=200,
        description="For a block: one short sentence to the person. Empty otherwise.",
    )

    @model_validator(mode="before")
    @classmethod
    def _only_a_block_has_a_reason(cls, data: Any) -> Any:
        """A model sometimes explains a queue: only a block's reason is ever shown."""
        if (
            isinstance(data, dict)
            and data.get("tier") != "block"
            and data.get("reason")
        ):
            data = {**data, "reason": ""}
        return data

    @model_validator(mode="after")
    def _a_block_says_why(self) -> Self:
        if self.tier == "block" and not (self.reason.strip() and self.categories):
            raise ValueError("a block needs a reason and at least one category")
        return self


class JudgeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    kind: Literal["comment", "username"]
    persona_id: UUID | None = Field(
        default=None,
        description="The agent whose post it is under, for the cost report. None: none.",
    )
