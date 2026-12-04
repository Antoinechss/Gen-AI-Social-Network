"""PostgresMediaJobs: media jobs and voice ids, shared by every worker."""

from collections.abc import Mapping
from typing import Any, cast
from uuid import UUID

from sqlalchemy import ColumnElement, and_, exists, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from genai_social.db.agent_tables import (
    MediaJobRow,
    MediaVoiceRow,
    VoiceApprovalRow,
)
from genai_social.db.engine import Sessions
from genai_social.media.jobs import JobKind, JobStatus, MediaJob


class PostgresMediaJobs:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def latest(self, key: str) -> MediaJob | None:
        query = (
            select(MediaJobRow)
            .where(MediaJobRow.key == key)
            .order_by(MediaJobRow.started_at.desc(), MediaJobRow.call_id)
            .limit(1)
        )
        async with self._sessions() as session:
            row = await session.scalar(query)
        return _job(row) if row else None

    async def save(self, job: MediaJob) -> None:
        values: dict[str, Any] = {
            "call_id": job.call_id,
            "key": job.key,
            "persona_id": job.persona_id,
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
        statement = insert(MediaJobRow).values(**values)
        changes = {name: value for name, value in values.items() if name != "call_id"}
        async with self._sessions.begin() as session:
            await session.execute(
                statement.on_conflict_do_update(
                    index_elements=[MediaJobRow.call_id], set_=changes
                )
            )

    async def voice(self, provider: str, clip_sha256: str) -> str | None:
        async with self._sessions() as session:
            row = await session.get(MediaVoiceRow, (provider, clip_sha256))
        return row.voice_id if row else None

    async def save_voice(self, provider: str, clip_sha256: str, voice_id: str) -> None:
        statement = insert(MediaVoiceRow).values(
            provider=provider, clip_sha256=clip_sha256, voice_id=voice_id
        )
        async with self._sessions.begin() as session:
            await session.execute(
                statement.on_conflict_do_update(
                    index_elements=[MediaVoiceRow.provider, MediaVoiceRow.clip_sha256],
                    set_={"voice_id": voice_id},
                )
            )

    async def voice_approved(
        self, persona_id: UUID, provider: str, clip_sha256: str
    ) -> bool:
        usable = usable_approval(persona_id, provider, clip_sha256)
        query = select(VoiceApprovalRow.id).where(usable).limit(1)
        async with self._sessions() as session:
            return await session.scalar(query) is not None

    async def claim_voice_approval(
        self, persona_id: UUID, provider: str, clip_sha256: str, call_id: UUID
    ) -> bool:
        # Locked, so that two workers can't both use it.
        query = (
            select(VoiceApprovalRow.id)
            .where(usable_approval(persona_id, provider, clip_sha256))
            .order_by(VoiceApprovalRow.approved_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        async with self._sessions.begin() as session:
            found = await session.scalar(query)
            if found is None:
                return False
            await session.execute(
                update(VoiceApprovalRow)
                .where(VoiceApprovalRow.id == found)
                .values(call_id=call_id)
            )
        return True


def usable_approval(
    persona_id: UUID, provider: str, clip_sha256: str
) -> ColumnElement[bool]:
    """Unused, or only used by a job that failed unbilled and can be retried."""
    failed_free = exists().where(
        MediaJobRow.call_id == VoiceApprovalRow.call_id,
        MediaJobRow.status.in_(("failed", "moderated")),
        MediaJobRow.can_retry,
    )
    return and_(
        VoiceApprovalRow.persona_id == persona_id,
        VoiceApprovalRow.provider == provider,
        VoiceApprovalRow.clip_sha256 == clip_sha256,
        or_(VoiceApprovalRow.call_id.is_(None), failed_free),
    )


def _job(row: MediaJobRow) -> MediaJob:
    return MediaJob(
        call_id=row.call_id,
        key=row.key,
        persona_id=row.persona_id,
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
