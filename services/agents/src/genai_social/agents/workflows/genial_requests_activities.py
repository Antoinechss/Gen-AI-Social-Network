"""Activities for GenialRequestsWorkflow: what owners asked of their genials (ADR 0075,
ADR 0076)."""

from collections.abc import Awaitable, Callable
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from temporalio import activity

if TYPE_CHECKING:  # the workflow's module imports this one, and schedules import it
    from genai_social.personas.erase import GenialErasure
    from genai_social.personas.owner_pauses import OwnerPauses


class GenialRequestsActivities:
    def __init__(self, erasure: "GenialErasure", pauses: "OwnerPauses") -> None:
        self._erasure = erasure
        self._pauses = pauses

    def all(self) -> list[Callable[..., Awaitable[Any]]]:
        return [self.erase, self.sync_pauses]

    @activity.defn(name="sync_owner_pauses")
    async def sync_pauses(self) -> dict[str, list[str]]:
        """Pause the genials their owner paused, and resume the ones they resumed.
        Idempotent: what Temporal didn't take is done at the next run."""
        return asdict(await self._pauses.run())

    @activity.defn(name="erase_deleted_genials")
    async def erase(self) -> dict[str, list[str]]:
        """Erase the genials their owner deleted, or whose owner's account was erased.
        Idempotent: what is not done yet is done at the next run."""
        return asdict(await self._erasure.run())
