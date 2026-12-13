"""The last step of the `finish` phase: the genial becomes part of the network (PR 5 of
docs/plans/spawn-wiring.md). The phase only knows this port."""

from typing import Protocol
from uuid import UUID

from genai_social.agents.reasoning.ports import PublicMedia
from genai_social.db.spawn_queue import SpawnView
from genai_social.spawn.run import SpawnRun


class Importer(Protocol):
    async def import_genial(self, spawn: SpawnView, run: SpawnRun) -> UUID:
        """Make the genial from the run: its persona row, files, voice, place and avatar,
        in a way that is safe to repeat. Returns the persona's id."""
        ...

    async def publish_genial(self, persona_id: UUID, public: PublicMedia) -> bool:
        """The owner approved the intro: the genial becomes visible, its avatar public and
        its voice its own. Safe to repeat."""
        ...


class ImportNotBuilt(RuntimeError):
    """Nothing imports a spawned genial yet: a spawn stops here, and the reaper refunds it.
    Spawning is switched off until it is."""


class UnbuiltImporter:
    async def import_genial(self, spawn: SpawnView, run: SpawnRun) -> UUID:
        raise ImportNotBuilt("importing a spawned genial is not built yet")

    async def publish_genial(self, persona_id: UUID, public: PublicMedia) -> bool:
        raise ImportNotBuilt("importing a spawned genial is not built yet")
