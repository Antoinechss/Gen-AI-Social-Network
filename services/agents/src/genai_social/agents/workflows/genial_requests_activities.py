"""Activities for GenialRequestsWorkflow: what owners asked of their genials (ADR 0075)."""

from collections.abc import Awaitable, Callable
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from temporalio import activity

if TYPE_CHECKING:  # the workflow's module imports this one, and schedules import it
    from genai_social.personas.erase import GenialErasure


class GenialRequestsActivities:
    def __init__(self, erasure: "GenialErasure") -> None:
        self._erasure = erasure

    def all(self) -> list[Callable[..., Awaitable[Any]]]:
        return [self.erase]

    @activity.defn(name="erase_deleted_genials")
    async def erase(self) -> dict[str, list[str]]:
        """Erase the genials their owner deleted, or whose owner's account was erased.
        Idempotent: what is not done yet is done at the next run."""
        return asdict(await self._erasure.run())
