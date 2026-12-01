"""The owner's side of voice approvals: giving and listing them. Only the admin command
uses this; workers can only check and use them (db/media.py)."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import select

from genai_social.db.agent_tables import PersonaRow, VoiceApprovalRow
from genai_social.db.engine import Sessions


@dataclass(frozen=True)
class Approval:
    handle: str
    provider: str
    clip_sha256: str
    approved_by: str
    approved_at: datetime
    call_id: UUID | None
    """The voice job that used it."""


class PostgresVoiceApprovals:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def approve(
        self, persona_id: UUID, provider: str, clip_sha256: str, approved_by: str
    ) -> datetime:
        """Add one approval, and return when it was given."""
        row = VoiceApprovalRow(
            id=uuid4(),
            persona_id=persona_id,
            provider=provider,
            clip_sha256=clip_sha256,
            approved_by=approved_by,
        )
        async with self._sessions.begin() as session:
            session.add(row)
            await session.flush()
            await session.refresh(row)
            return row.approved_at

    async def all(self) -> tuple[Approval, ...]:
        query = (
            select(VoiceApprovalRow, PersonaRow.handle)
            .join(PersonaRow, PersonaRow.id == VoiceApprovalRow.persona_id)
            .order_by(VoiceApprovalRow.approved_at)
        )
        async with self._sessions() as session:
            rows = (await session.execute(query)).all()
        return tuple(
            Approval(
                handle,
                row.provider,
                row.clip_sha256,
                row.approved_by,
                row.approved_at,
                row.call_id,
            )
            for row, handle in rows
        )
