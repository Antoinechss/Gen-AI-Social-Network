"""Erasing the genials their owner deleted, or whose owner's account was erased (ADR 0075).

services/api writes a row in `platform.genial_deletions` and hides the genial at once. The
worker's genial requests job (agents/workflows/genial_requests_workflow.py) calls
`GenialErasure.run` every minute, and for each genial does what `personas purge` does
(ADR 0047), with the purge's own code, but without an export, a backup or the guard against a
person's genial: erasing that person's genial is the point.

1. Archive it, so the engine leaves it alone (no new post, reply or reflection).
2. Delete its Temporal schedules. If a run of it is still going, stop there: the next minute
   tries again, and nothing new can start meanwhile.
3. Delete its files in the private bucket (those no other genial uses) and its assets folder.
4. Delete its rows in one transaction (its comments elsewhere, others' relationship rows that
   name it, the persona, which cascades to everything else: posts, comments on them, memory,
   story, the deletion row) and reserve its handle. The purge's check that no row is left
   undoes it all if a table was missed.
5. Sync the public bucket, which removes the published files, and delete its closed workflow
   histories. Both are tried again by themselves if they fail: the media sync runs every
   5 minutes.

Files go before rows, so that a failure leaves the request in place to be tried again.
"""

import logging
import shutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import text

from genai_social.agents.schemas.shared import ASSETS_ROOT
from genai_social.db.engine import Sessions
from genai_social.media.storage import MediaStorage
from genai_social.personas import inventory
from genai_social.personas.archive import set_archived
from genai_social.personas.old_runs import Runs
from genai_social.personas.purge import delete_rows

logger = logging.getLogger(__name__)

BATCH = 5
"""Genials erased in one run: the rest wait for the next minute."""
REASONS = {
    "owner": "deleted by its owner",
    "account_erased": "its owner's account was erased",
}


@dataclass
class Erased:
    erased: list[str] = field(default_factory=list)
    waiting: list[str] = field(default_factory=list)
    """A run of theirs was still going: tried again next time."""
    failed: list[str] = field(default_factory=list)


@dataclass
class GenialErasure:
    sessions: Sessions
    storage: MediaStorage
    public_sync: Callable[[], Awaitable[Any]]
    assets_dir: Path
    runs: Runs
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))

    async def run(self) -> Erased:
        done = Erased()
        async with self.sessions() as session:
            due = (
                await session.execute(
                    text(
                        "SELECT d.persona_id, p.handle, d.reason "
                        "FROM platform.genial_deletions d "
                        "JOIN agent.personas p ON p.id = d.persona_id "
                        "ORDER BY d.attempted_at NULLS FIRST, d.requested_at LIMIT :n"
                    ),
                    {"n": BATCH},
                )
            ).all()
        for persona_id, handle, reason in due:
            try:
                if await self._erase(persona_id, handle, reason):
                    done.erased.append(handle)
                else:
                    done.waiting.append(handle)
                    await self._attempted(persona_id, "a run is still going")
            except Exception as exc:  # noqa: BLE001 - one genial mustn't stop the rest
                logger.error("@%s not erased yet: %s", handle, type(exc).__name__)
                done.failed.append(handle)
                await self._attempted(persona_id, type(exc).__name__)
        if done.erased:
            try:
                await self.public_sync()
            except Exception as exc:  # noqa: BLE001 - the media sync runs every 5 minutes
                logger.warning("public media not synced now: %s", type(exc).__name__)
            for handle in done.erased:
                try:
                    await self.runs.delete_closed(handle)
                except Exception as exc:  # noqa: BLE001 - histories expire by themselves
                    logger.warning(
                        "@%s: closed runs not deleted: %s", handle, type(exc).__name__
                    )
            logger.info("erased %d genial(s): %s", len(done.erased), done.erased)
        return done

    async def _erase(self, persona_id: UUID, handle: str, reason: str) -> bool:
        why = REASONS.get(reason, reason)
        await set_archived(self.sessions, [handle], why, "owner")
        await self.runs.delete_schedules(handle)
        if await self.runs.running(handle):
            return False
        [found] = await inventory.gather(
            self.sessions, [handle], assets_dir=self.assets_dir
        )
        shared = await inventory.shared_media(self.sessions, [found])
        for name in found.media_names:
            if name not in shared:
                self.storage.delete(f"media://{name}")
        folder = self.assets_dir / ASSETS_ROOT / handle
        if folder.is_dir():
            shutil.rmtree(folder)
        tables = await inventory.tables(self.sessions)
        await delete_rows(
            self.sessions,
            [found],
            tables,
            reserved_because=f"erased genial, {why}, ADR 0075 ({self.clock():%Y-%m-%d})",
        )
        return True

    async def _attempted(self, persona_id: UUID, failure: str) -> None:
        async with self.sessions.begin() as session:
            await session.execute(
                text(
                    "UPDATE platform.genial_deletions SET attempts = attempts + 1, "
                    "attempted_at = :now, failure = :failure WHERE persona_id = :id"
                ),
                {"now": self.clock(), "failure": failure[:200], "id": persona_id},
            )
