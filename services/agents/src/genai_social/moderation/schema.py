"""What the API asks, and what the judge answers."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_TEXT_CHARS = 1000
"""A comment's longest text; usernames are far shorter, and a suggestion's fields
together fit."""

Kind = Literal["comment", "username", "suggestion"]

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
SuggestionCategory = Literal[
    "real_person",
    "brand",
    "minor",
    "sexual",
    "sexual_minors",
    "threat",
    "self_harm",
    "private_data",
    "hate",
    "harassment",
]
"""What a suggested genial can be refused for: comments' categories, and the ones only a
suggestion has. A comment's verdict never uses the latter."""

SUGGESTION_REASONS: dict[str, str] = {
    **FALLBACK_REASONS,
    "real_person": "A genial can't be a real person or be based on one.",
    "brand": "Real brands and other people's characters aren't allowed.",
    "minor": "A genial is always an adult, and never looks younger.",
    "sexual": "Sexual content isn't allowed.",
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
        return _with_reason(data, FALLBACK_REASONS)


def _with_reason(data: Any, reasons: dict[str, str]) -> Any:
    if not isinstance(data, dict) or data.get("tier") not in ("block", "queue"):
        return data
    reason = data.get("reason", "")
    if not isinstance(reason, str) or reason.strip():
        return data
    categories = data.get("categories")
    if not isinstance(categories, list | tuple):  # refused by the field's check
        categories = ()
    first = next((c for c in categories if isinstance(c, str)), "")
    return data | {"reason": reasons.get(first, DEFAULT_REASON)}


class SuggestionVerdict(BaseModel):
    """The model's answer on a suggested genial (config/moderation_suggestion_policy.md).
    services/api lists a suggestion only on `publish`: anything else, and no answer,
    leaves it unseen."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tier: Tier = Field(description="block, queue or publish, as the policy says.")
    categories: tuple[SuggestionCategory, ...] = Field(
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

    @model_validator(mode="before")
    @classmethod
    def strict(cls, data: Any) -> Any:
        """A publish that names a category contradicts itself: a person looks instead.
        A block or a queue always has a reason."""
        if (
            isinstance(data, dict)
            and data.get("tier") == "publish"
            and data.get("categories")
        ):
            data = data | {"tier": "queue"}
        return _with_reason(data, SUGGESTION_REASONS)


class JudgeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    kind: Kind
