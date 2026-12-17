"""The server's store of a spawn run: `platform.spawns.state` (the run itself), with the
rows the API reads (`spawn_looks`, `spawn_voices`) kept in step. Files (the persona's
assets, the voice samples) are in a folder on the worker's machine, as for the CLI."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from genai_social.db.engine import Sessions
from genai_social.db.spawn_tables import SpawnLookRow, SpawnRow, SpawnVoiceRow
from genai_social.spawn.run import NoSuchRun, SpawnRun

URIS = "uris.json"
"""In a run's folder: the URIs of every file the run made, to delete them later."""


class PostgresSpawnStore:
    def __init__(self, sessions: Sessions, root: Path) -> None:
        self._sessions = sessions
        self._root = root

    def new_id(self) -> str:
        """For a spawn made outside the API (the API makes its own, a uuid)."""
        return str(uuid4())

    def folder(self, run_id: str) -> Path:
        path = self._root / str(UUID(run_id))  # a uuid: never a path
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        return path

    def assets(self, run_id: str) -> Path:
        return self.folder(run_id)

    async def load(self, run_id: str) -> SpawnRun:
        async with self._sessions() as session:
            state = await session.scalar(
                select(SpawnRow.state).where(SpawnRow.id == UUID(run_id))
            )
        if state is None:
            raise NoSuchRun(f"no run {run_id}")
        return SpawnRun.model_validate(state)

    async def save(self, run: SpawnRun) -> None:
        spawn_id = UUID(run.run_id)
        async with self._sessions.begin() as session:
            row = await session.get(SpawnRow, spawn_id, with_for_update=True)
            if row is None:
                raise NoSuchRun(f"no run {run.run_id}")
            row.state = run.model_dump(mode="json")
            row.voice_kind = run.voice_kind
            row.updated_at = datetime.now(UTC)
            await self._looks(session, run, spawn_id)
            await self._voices(session, run, spawn_id)
        self._write_uris(run)

    def _write_uris(self, run: SpawnRun) -> None:
        """Every media file the run has made, in its folder: what is left to delete when
        the spawn's rows are gone (the account was erased), as the sweep needs
        (`spawn/sweep.py`)."""
        uris = [look.media_uri for look in run.looks]
        uris += [angle.media_uri for angle in run.angles]
        uris += [option.media_uri for option in run.voice_options if option.media_uri]
        uris += [option.video_uri for option in run.voice_options if option.video_uri]
        if run.intro is not None:
            uris.append(run.intro.media_uri)
        path = self.folder(run.run_id) / URIS
        previous = set(json.loads(path.read_text()) if path.exists() else [])
        merged = sorted(previous | set(uris))  # replaced sets were made too
        temporary = path.with_name(f".{URIS}.tmp")
        temporary.write_text(json.dumps(merged))
        os.replace(temporary, path)

    @staticmethod
    async def _looks(session: AsyncSession, run: SpawnRun, spawn_id: UUID) -> None:
        """The current set is `attempts["looks"] + 1`: a redo or a try again makes the next."""
        number = run.attempts.get("looks", 0) + 1
        known = set(
            await session.scalars(
                select(SpawnLookRow.id).where(SpawnLookRow.spawn_id == spawn_id)
            )
        )
        await session.execute(
            update(SpawnLookRow)
            .where(SpawnLookRow.spawn_id == spawn_id, SpawnLookRow.set_number != number)
            .values(current=False)
        )
        for look in run.looks:
            if look.id not in known:
                session.add(
                    SpawnLookRow(
                        id=look.id,
                        spawn_id=spawn_id,
                        set_number=number,
                        position=look.index,
                        prompt=look.prompt,
                        media_uri=look.media_uri,
                        passed_check=look.passed_check,
                        current=True,
                    )
                )

    @staticmethod
    async def _voices(session: AsyncSession, run: SpawnRun, spawn_id: UUID) -> None:
        """The samples of this run: the ones of an earlier set (a new call) are replaced."""
        keep = {option.id for option in run.voice_options}
        known = {
            voice.id: voice
            for voice in await session.scalars(
                select(SpawnVoiceRow).where(SpawnVoiceRow.spawn_id == spawn_id)
            )
        }
        for voice_id, voice in known.items():
            if voice_id not in keep:
                await session.delete(voice)
        await session.flush()
        for option in run.voice_options:
            if option.id not in known:
                session.add(
                    SpawnVoiceRow(
                        id=option.id,
                        spawn_id=spawn_id,
                        position=option.index,
                        model=option.model,
                        media_uri=option.media_uri,
                        seconds=option.seconds,
                        clip_sha256=option.sha256,
                        video_uri=option.video_uri or None,
                        keepable=option.keepable,
                    )
                )
