"""What the judge answers: a tier, and for a block the reason the person is shown."""

from dataclasses import dataclass
from typing import Literal

Tier = Literal["block", "queue", "publish"]
TIERS: tuple[Tier, ...] = ("block", "queue", "publish")
CATEGORIES = frozenset(
    {"sexual_minors", "threat", "self_harm", "private_data", "hate", "harassment"}
)
MAX_REASON_CHARS = 200


@dataclass(frozen=True)
class Verdict:
    tier: Tier
    categories: tuple[str, ...] = ()
    reason: str = ""
    """For a block: one short sentence for the person. Empty otherwise."""
