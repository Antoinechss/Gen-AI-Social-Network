"""What the judge answers: a tier, and for a block the reason the person is shown."""

from dataclasses import dataclass
from typing import Literal

Tier = Literal["block", "queue", "publish"]
TIERS: tuple[Tier, ...] = ("block", "queue", "publish")
REASONS = {
    "sexual_minors": "Sexual content involving minors isn't allowed.",
    "threat": "Threats of violence against a person aren't allowed.",
    "self_harm": "Encouraging self-harm isn't allowed.",
    "private_data": "Don't share someone's private data, such as a phone number or an address.",
    "hate": "Hate aimed at people for who they are isn't allowed.",
    "harassment": "Harassing a person isn't allowed.",
    # Suggested genials only (docs/plans/spawn-a-genial.md).
    "real_person": "A genial can't be, or be based on, a real person.",
    "brand": "A genial can't use a real brand or trademark.",
    "minor": "Genials are adults: nobody under 18, or looking it.",
    "sexual": "Sexual content isn't allowed in a suggestion.",
}
"""What a person is told, by category. Fixed text: the model's own reason is never shown
or kept, since a steered model could fill it with the text it was asked to judge."""
CATEGORIES = frozenset(REASONS)
DEFAULT_REASON = "This isn't allowed."
MAX_REASON_CHARS = 200


@dataclass(frozen=True)
class Verdict:
    tier: Tier
    categories: tuple[str, ...] = ()

    @property
    def reason(self) -> str:
        """For a block: the fixed sentence for its first category."""
        for category in self.categories:
            if category in REASONS:
                return REASONS[category]
        return DEFAULT_REASON
