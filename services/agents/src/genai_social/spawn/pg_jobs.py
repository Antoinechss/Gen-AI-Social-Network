"""The media jobs of a spawn, in Postgres (the `MediaJobs` port of media/jobs.py).

The twin of `PostgresMediaJobs` for a spawn that has no persona row yet: its jobs and
voices are in `platform.spawn_jobs` and `spawn_media_voices`, and the voice approval is the
one the API wrote when the spawner picked (`spawn_approvals`, ADR 0039). The same rules: a
job is saved before it is sent, and one that may have been sent is never sent again; an
approval pays for one `create-voice` job of that exact sample, or again if that job failed
without being billed. The persona id the media client passes is ignored: a spawn is one
scope."""

from collections.abc import Mapping
from typing import Any, cast
from uuid import UUID

from sqlalchemy import ColumnElement, and_, exists, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from genai_social.db.engine import Sessions
from genai_social.db.spawn_tables import (
    SpawnApprovalRow,
    SpawnJobRow,
    SpawnMediaVoiceRow,
)
from genai_social.media.jobs import JobKind, JobStatus, MediaJob


class PostgresSpawnJobs:
    def __init__(self, sessions: Sessions, spawn_id: UUID) -> None:
        self._sessions = sessions
        self._spawn_id = spawn_id

    async def latest(self, key: str) -> MediaJob | None:
        query = (
            select(SpawnJobRow)
            .where(SpawnJobRow.spawn_id == self._spawn_id, SpawnJobRow.key == key)
            .order_by(SpawnJobRow.started_at.desc(), SpawnJobRow.call_id)
            .limit(1)
        )
        async with self._sessions() as session:
            row = await session.scalar(query)
        return self._job(row) if row else None

    async def save(self, job: MediaJob) -> None:
        values: dict[str, Any] = {
            "call_id": job.call_id,
            "spawn_id": self._spawn_id,
            "key": job.key,
            "provider": job.provider,
            "model": job.model,
            "kind": job.kind,
            "started_at": job.started_at,
            "status": job.status,
            "ref": dict(job.ref),
            "output": job.output,
            "reported_usd": job.reported_usd,
            "media_uri": job.media_uri,
            "error": job.error,
            "can_retry": job.can_retry,
        }
        changes = {k: v for k, v in values.items() if k not in ("call_id", "spawn_id")}
        async with self._sessions.begin() as session:
            await session.execute(
                insert(SpawnJobRow)
                .values(**values)
                .on_conflict_do_update(
                    index_elements=[SpawnJobRow.call_id], set_=changes
                )
            )

    async def voice(self, provider: str, clip_sha256: str) -> str | None:
        async with self._sessions() as session:
            row = await session.get(SpawnMediaVoiceRow, (provider, clip_sha256))
        return row.voice_id if row else None

    async def save_voice(self, provider: str, clip_sha256: str, voice_id: str) -> None:
        statement = insert(SpawnMediaVoiceRow).values(
            provider=provider, clip_sha256=clip_sha256, voice_id=voice_id
        )
        async with self._sessions.begin() as session:
            await session.execute(
                statement.on_conflict_do_update(
                    index_elements=[
                        SpawnMediaVoiceRow.provider,
                        SpawnMediaVoiceRow.clip_sha256,
                    ],
                    set_={"voice_id": voice_id},
                )
            )

    async def voice_approved(
        self, persona_id: UUID, provider: str, clip_sha256: str
    ) -> bool:
        query = (
            select(SpawnApprovalRow.id)
            .where(self._usable(provider, clip_sha256))
            .limit(1)
        )
        async with self._sessions() as session:
            return await session.scalar(query) is not None

    async def claim_voice_approval(
        self, persona_id: UUID, provider: str, clip_sha256: str, call_id: UUID
    ) -> bool:
        # Locked, so that two workers can't both use it.
        query = (
            select(SpawnApprovalRow.id)
            .where(self._usable(provider, clip_sha256))
            .order_by(SpawnApprovalRow.approved_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        async with self._sessions.begin() as session:
            found = await session.scalar(query)
            if found is None:
                return False
            await session.execute(
                update(SpawnApprovalRow)
                .where(SpawnApprovalRow.id == found)
                .values(call_id=call_id)
            )
        return True

    def _usable(self, provider: str, clip_sha256: str) -> ColumnElement[bool]:
        """Unused, or only used by a job that failed unbilled and can be retried."""
        failed_free = exists().where(
            SpawnJobRow.call_id == SpawnApprovalRow.call_id,
            SpawnJobRow.status.in_(("failed", "moderated")),
            SpawnJobRow.can_retry,
        )
        return and_(
            SpawnApprovalRow.spawn_id == self._spawn_id,
            SpawnApprovalRow.provider == provider,
            SpawnApprovalRow.clip_sha256 == clip_sha256,
            or_(SpawnApprovalRow.call_id.is_(None), failed_free),
        )

    def _job(self, row: SpawnJobRow) -> MediaJob:
        return MediaJob(
            call_id=row.call_id,
            key=row.key,
            persona_id=self._spawn_id,
            provider=row.provider,
            model=row.model,
            kind=cast(JobKind, row.kind),
            started_at=row.started_at,
            status=cast(JobStatus, row.status),
            ref=cast(Mapping[str, str], row.ref),
            output=row.output,
            reported_usd=row.reported_usd,
            media_uri=row.media_uri,
            error=row.error,
            can_retry=row.can_retry,
        )
