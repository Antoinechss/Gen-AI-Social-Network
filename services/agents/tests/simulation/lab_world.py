"""The lab's stand-ins for what the API writes: the owner's nudges and the genial's
entitlements (one post per slot of the day, in the scenario's format)."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, cast
from uuid import UUID, uuid4

from genai_social.agents.reasoning.context import NudgeHint
from genai_social.agents.reasoning.ports import Entitlements
from tests.simulation.world import SimClock


@dataclass
class LabNudge:
    hint: NudgeHint
    at: datetime
    used_at: datetime | None = None
    offered: int = 0
    """How many plans saw it."""


@dataclass
class LabNudges:
    """The Nudges port. A nudge exists from the time the scenario gives it."""

    clock: SimClock
    nudges: list[LabNudge] = field(default_factory=list)

    def add(self, text: str, at: datetime) -> LabNudge:
        nudge = LabNudge(NudgeHint(id=uuid4(), text=text), at)
        self.nudges.append(nudge)
        return nudge

    async def unused(self, persona_id: UUID, limit: int) -> list[NudgeHint]:
        found = [n for n in self.nudges if n.used_at is None and n.at <= self.clock.now]
        found.sort(key=lambda n: n.at)
        for nudge in found[:limit]:
            nudge.offered += 1
        return [n.hint for n in found[:limit]]

    async def take(self, persona_id: UUID, run_key: str, ids: Sequence[UUID]) -> None:
        pass

    async def filming(self, persona_id: UUID, run_key: str) -> None:
        pass

    async def release(self, run_key: str) -> None:
        pass

    async def mark_used(
        self, ids: Sequence[UUID], now: datetime, post_id: UUID | None = None
    ) -> None:
        for nudge in self.nudges:
            if nudge.hint.id in ids and nudge.used_at is None:
                nudge.used_at = now


class LabEntitlements:
    """Every genial is a spawned one with a post in each slot (ADR 0043). The slot is
    the end of the post's workflow id, as the simulation names it."""

    def __init__(self, formats: Sequence[str]) -> None:
        self.formats = tuple(formats)
        self.held: dict[str, Literal["photo", "video"]] = {}

    async def is_spawned(self, persona_id: UUID) -> bool:
        return True

    async def claim(
        self, persona_id: UUID, run_key: str, now: datetime, big: bool | None = None
    ) -> Literal["photo", "video"] | None:
        if run_key not in self.held:
            self.held[run_key] = self.kind(persona_id, run_key, now, big)
        return self.held[run_key]

    def kind(
        self, persona_id: UUID, run_key: str, now: datetime, big: bool | None
    ) -> Literal["photo", "video"]:
        slot = int(run_key.split("/", 1)[0].rsplit("-", 1)[1])
        return cast(Literal["photo", "video"], self.formats[slot])

    async def holds(self, run_key: str) -> bool:
        return run_key in self.held

    async def release(self, run_key: str, now: datetime) -> bool:
        self.held.pop(run_key, None)
        return True

    @property
    def port(self) -> Entitlements:
        """The post steps only use the four methods above."""
        return cast(Entitlements, self)
