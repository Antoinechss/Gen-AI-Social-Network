"""What is left behind by spawns, and is cleaned up (docs/plans/spawn-wiring.md):

- **An erased account:** its spawn rows are deleted with it, but the files its spawns made
  stay in storage and in the worker's folder. A run's folder has `uris.json`, the list of its
  files: a folder with no spawn row any more is removed with them.
- **Candidates, 7 days after the spawn ended** (`failed` or `expired`) or after the
  genial was made (the looks and voices that were not picked): the files are deleted and
  the rows say so (`deleted_at`).
- **The form's text, 30 days after the spawn ended without a genial:** blanked, with the
  run's own copy of it.

Everything here is safe to repeat. It only ever deletes spawn candidates: never a file a
post shows or a genial's avatar."""

import json
import logging
import shutil
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import null, or_, select, update

from genai_social.db.engine import Sessions
from genai_social.db.spawn_tables import SpawnLookRow, SpawnRow, SpawnVoiceRow
from genai_social.media.storage import MediaStorage
from genai_social.spawn.pg_store import URIS

logger = logging.getLogger(__name__)

FILES_AFTER = timedelta(days=7)
FORM_AFTER = timedelta(days=30)


@dataclass(frozen=True)
class Swept:
    folders: int = 0
    files: int = 0
    forms: int = 0


class SpawnSweeper:
    def __init__(self, sessions: Sessions, root: Path, storage: MediaStorage) -> None:
        self._sessions = sessions
        self._root = root
        self._storage = storage

    async def sweep(self, now: datetime) -> Swept:
        folders, orphan_files = await self._orphans()
        files = orphan_files + await self._candidates(now)
        return Swept(folders=folders, files=files, forms=await self._forms(now))

    # --- An erased account's spawns ---

    async def _orphans(self) -> tuple[int, int]:
        if not self._root.is_dir():
            return 0, 0
        folders = [p for p in self._root.iterdir() if p.is_dir() and _uuid(p.name)]
        if not folders:
            return 0, 0
        async with self._sessions() as session:
            alive = set(
                await session.scalars(
                    select(SpawnRow.id).where(
                        SpawnRow.id.in_([UUID(p.name) for p in folders])
                    )
                )
            )
        removed = files = 0
        for folder in folders:
            if UUID(folder.name) in alive:
                continue
            for uri in _uris(folder):
                self._storage.delete(uri)
                files += 1
            shutil.rmtree(folder, ignore_errors=True)
            removed += 1
        return removed, files

    # --- Candidates nobody will see ---

    async def _candidates(self, now: datetime) -> int:
        cutoff = now - FILES_AFTER
        deleted = 0
        async with self._sessions.begin() as session:
            ended = (
                select(SpawnRow.id).where(
                    SpawnRow.updated_at < cutoff,
                    SpawnRow.status.in_(("failed", "expired", "spawned")),
                )
            ).scalar_subquery()
            for table, picked in (
                (SpawnLookRow, SpawnRow.chosen_look_id),
                (SpawnVoiceRow, SpawnRow.chosen_voice_id),
            ):
                rows = (
                    await session.execute(
                        select(table.id, *_files(table))
                        .join(SpawnRow, SpawnRow.id == table.spawn_id)
                        .where(
                            table.spawn_id.in_(ended),
                            table.deleted_at.is_(None),
                            or_(picked.is_(None), table.id != picked),
                        )
                    )
                ).all()
                for _, *uris in rows:
                    for uri in uris:
                        if uri:
                            self._storage.delete(uri)
                            deleted += 1
                await session.execute(
                    update(table)
                    .where(table.id.in_([row[0] for row in rows]))
                    .values(deleted_at=now)
                )
        return deleted

    # --- The form's text ---

    async def _forms(self, now: datetime) -> int:
        async with self._sessions.begin() as session:
            done = await session.execute(
                update(SpawnRow)
                .where(
                    SpawnRow.updated_at < now - FORM_AFTER,
                    SpawnRow.status.in_(("failed", "expired")),
                    SpawnRow.form.is_not(None),
                )
                .values(form=null(), state=null(), form_blanked_at=now)
            )
        return int(done.rowcount or 0)  # type: ignore[attr-defined]


def _files(table: type[SpawnLookRow] | type[SpawnVoiceRow]) -> list[Any]:
    """The columns of a candidate that name a file: a voice clip has its video too."""
    if table is SpawnVoiceRow:
        return [SpawnVoiceRow.media_uri, SpawnVoiceRow.video_uri]
    return [table.media_uri]


def _uuid(name: str) -> bool:
    try:
        UUID(name)
    except ValueError:
        return False
    return True


def _uris(folder: Path) -> list[str]:
    try:
        found = json.loads((folder / URIS).read_text())
    except (FileNotFoundError, ValueError):
        return []
    return [uri for uri in found if isinstance(uri, str)]
