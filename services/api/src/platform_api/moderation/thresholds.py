"""config/moderation.toml: what a score means. Change it, never the code, to tune."""

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_PATH = Path(__file__).resolve().parents[3] / "config" / "moderation.toml"

Tier = Literal["block", "queue", "publish"]


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    block: float | None = Field(default=None, ge=0, le=1)
    queue: float | None = Field(default=None, ge=0, le=1)
    reason: str | None = Field(default=None, max_length=200)
    """Shown to the user when it blocks. Required with `block`."""


class Retry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    window_minutes: int = Field(gt=0, le=24 * 60)


class Thresholds(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    retry: Retry
    categories: Mapping[str, Rule]

    @property
    def retry_window(self) -> timedelta:
        return timedelta(minutes=self.retry.window_minutes)


@dataclass(frozen=True)
class Decision:
    tier: Tier
    categories: tuple[str, ...] = ()
    """The categories at or over the threshold that decided it."""
    reason: str | None = None
    """For a block: what the user is told."""


def load_thresholds(path: Path | None = None) -> Thresholds:
    with (path or DEFAULT_PATH).open("rb") as file:
        found = Thresholds.model_validate(tomllib.load(file))
    for name, rule in found.categories.items():
        if rule.block is not None and not rule.reason:
            raise ValueError(f"category {name!r} blocks, so it needs a reason")
        if (
            rule.block is not None
            and rule.queue is not None
            and rule.queue > rule.block
        ):
            raise ValueError(f"category {name!r}: queue is over block")
    return found


def decide(scores: Mapping[str, float], thresholds: Thresholds) -> Decision:
    """The strictest tier any category reaches. A block's reason is the one of the
    category that is furthest over its threshold."""
    blocked: list[tuple[float, str, str]] = []
    queued: list[str] = []
    for name, rule in thresholds.categories.items():
        score = scores.get(name, 0.0)
        if rule.block is not None and score >= rule.block:
            blocked.append((score - rule.block, name, rule.reason or ""))
        elif rule.queue is not None and score >= rule.queue:
            queued.append(name)
    if blocked:
        blocked.sort(reverse=True)
        return Decision("block", tuple(name for _, name, _ in blocked), blocked[0][2])
    if queued:
        return Decision("queue", tuple(queued))
    return Decision("publish")
