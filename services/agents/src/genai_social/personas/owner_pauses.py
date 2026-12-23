"""Carries out owners' pauses (ADR 0076): services/api writes platform.genial_pauses; this
copies it into agent.persona_pauses (by "owner") and pauses the genial's schedules, and
lifts the owner's pause, and only that, once the owner resumes.

A pause by the team takes over an owner's (admin/agents.py): resuming then lifts nothing,
and once the team lifts theirs, the owner's pause, if still asked for, comes back here."""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from genai_social.admin.signals import ScheduleSwitch, SignalFailed
from genai_social.db.agent_tables import PersonaPauseRow, PersonaRow
from genai_social.db.api_tables import GenialDeletionRow, GenialPauseRow
from genai_social.db.engine import Sessions
from genai_social.db.pauses import OWNER_PAUSE_REASON, OWNER_PAUSED_BY

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PausesSynced:
    paused: list[str] = field(default_factory=list)
    resumed: list[str] = field(default_factory=list)
    unreachable: list[str] = field(default_factory=list)
    """Genials whose schedules Temporal didn't change: tried again at the next run."""


class OwnerPauses:
    def __init__(
        self,
        sessions: Sessions,
        switch: ScheduleSwitch,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._switch = switch
        self._clock = clock

    async def run(self) -> PausesSynced:
        done = PausesSynced()
        async with self._sessions() as session:
            asked = (
                await session.execute(
                    select(PersonaRow.id, PersonaRow.handle)
                    .join(GenialPauseRow, GenialPauseRow.persona_id == PersonaRow.id)
                    .where(
                        PersonaRow.archived_at.is_(None),
                        PersonaRow.id.not_in(select(PersonaPauseRow.persona_id)),
                        PersonaRow.id.not_in(select(GenialDeletionRow.persona_id)),
                    )
                    .order_by(PersonaRow.handle)
                )
            ).all()
            lifted = (
                await session.execute(
                    select(
                        PersonaRow.id,
                        PersonaRow.handle,
                        PersonaRow.status,
                        PersonaRow.archived_at,
                    )
                    .join(PersonaPauseRow, PersonaPauseRow.persona_id == PersonaRow.id)
                    .where(
                        PersonaPauseRow.paused_by == OWNER_PAUSED_BY,
                        PersonaRow.id.not_in(select(GenialPauseRow.persona_id)),
                    )
                    .order_by(PersonaRow.handle)
                )
            ).all()
        for persona_id, handle in asked:
            try:
                # Schedules first: if Temporal doesn't answer, nothing is recorded and
                # the next run tries again.
                await self._switch.pause(handle)
            except SignalFailed:
                logger.warning("couldn't pause the schedules of %s", handle)
                done.unreachable.append(handle)
                continue
            async with self._sessions.begin() as session:
                await session.execute(
                    insert(PersonaPauseRow)
                    .values(
                        persona_id=persona_id,
                        reason=OWNER_PAUSE_REASON,
                        paused_by=OWNER_PAUSED_BY,
                        paused_at=self._clock(),
                    )
                    .on_conflict_do_nothing()
                )
            done.paused.append(handle)
        for persona_id, handle, status, archived_at in lifted:
            try:
                # The switch lets them run only if the persona is active and schedules
                # are on; the row goes after, so a failure is tried again.
                # An archived genial stays paused: only `personas unarchive` restarts it.
                await self._switch.resume(
                    handle, "archived" if archived_at is not None else status
                )
            except SignalFailed:
                logger.warning("couldn't resume the schedules of %s", handle)
                done.unreachable.append(handle)
                continue
            async with self._sessions.begin() as session:
                await session.execute(
                    delete(PersonaPauseRow).where(
                        PersonaPauseRow.persona_id == persona_id,
                        PersonaPauseRow.paused_by == OWNER_PAUSED_BY,
                    )
                )
            done.resumed.append(handle)
        return done
