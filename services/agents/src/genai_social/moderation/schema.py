"""What the API asks, and what the judge answers."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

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
        description="For a block: one short sentence for the person. Empty otherwise.",
    )
    """For the admin's eyes at most: services/api shows the person a fixed sentence for
    the category, never this text, which a steered model could fill with the user's own
    words."""


class JudgeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    kind: Literal["comment", "username"]
