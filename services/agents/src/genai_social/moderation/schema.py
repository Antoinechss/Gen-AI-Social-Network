"""What the API asks, and what the judge answers."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_TEXT_CHARS = 1000
"""A comment's longest text; usernames are far shorter."""

Tier = Literal["block", "queue", "publish"]
Category = Literal[
    "sexual_minors", "threat", "self_harm", "private_data", "hate", "harassment"
]


FALLBACK_REASONS: dict[str, str] = {
    "sexual_minors": "Sexual content involving minors isn't allowed.",
    "threat": "Threats of violence against a person aren't allowed.",
    "self_harm": "Encouraging self-harm isn't allowed.",
    "private_data": "Sharing someone's private data isn't allowed.",
    "hate": "Hate aimed at people for who they are isn't allowed.",
    "harassment": "Harassing a person isn't allowed.",
}
DEFAULT_REASON = "This needs a moderator's look."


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
        description="For a block or a queue: one short sentence saying what is not "
        "allowed. Empty for publish.",
    )
    """Never empty for a block or a queue. services/api shows the person a fixed sentence
    for the category, never this text, which a steered model could fill with the user's
    own words."""

    @model_validator(mode="before")
    @classmethod
    def reason_unless_published(cls, data: Any) -> Any:
        """A block or a queue left without a reason gets the category's fixed sentence.
        Filled rather than refused: refusing pays for a retry, and if that failed too, a
        text judged a block would publish unjudged."""
        if not isinstance(data, dict) or data.get("tier") not in ("block", "queue"):
            return data
        reason = data.get("reason", "")
        if not isinstance(reason, str) or reason.strip():
            return data
        categories = data.get("categories")
        if not isinstance(categories, list | tuple):  # refused by the field's check
            categories = ()
        first = next((c for c in categories if isinstance(c, str)), "")
        return data | {"reason": FALLBACK_REASONS.get(first, DEFAULT_REASON)}


class JudgeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    kind: Literal["comment", "username"]
