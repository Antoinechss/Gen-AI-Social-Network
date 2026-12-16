"""Stopping a genial's posts after several in a row were dropped (ADR 0043).

A run that is dropped costs its model calls, and nothing but the daily budget stops the next one
from doing the same tomorrow. After `DROPS_IN_A_ROW` post runs in a row ended dropped, the genial's
posts stop (replies and the story go on) until the owner resumes it
(`python -m genai_social.posting resume <handle>`). What happened to each run is what the cost ledger
tags it with (`outcome`), so nothing new is recorded per run; only the stop is."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from genai_social.db.agent_tables import CostEventRow, PersonaRow, PostStopRow
from genai_social.db.engine import Sessions

DROPS_IN_A_ROW = 3


class PostgresPostStops:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def is_stopped(self, persona_id: UUID) -> bool:
        async with self._sessions() as session:
            stopped = await session.scalar(
                select(PostStopRow.stopped_at).where(
                    PostStopRow.persona_id == persona_id
                )
            )
        return stopped is not None

    async def after_drop(self, run_id: str, now: datetime) -> bool:
        """A post run ended dropped: if it is the `DROPS_IN_A_ROW`th in a row (counting only
        since the last resume), the genial's posts stop. True only when it stopped just now."""
        async with self._sessions.begin() as session:
            persona_id = await session.scalar(
                select(CostEventRow.persona_id)
                .where(
                    CostEventRow.run_id == run_id, CostEventRow.persona_id.is_not(None)
                )
                .limit(1)
            )
            if persona_id is None:
                return False
            row = await session.get(PostStopRow, persona_id, with_for_update=True)
            if row is not None and row.stopped_at is not None:
                return False
            runs = (
                select(CostEventRow.outcome)
                .where(
                    CostEventRow.persona_id == persona_id,
                    CostEventRow.workflow_id.like("post-%"),
                    CostEventRow.outcome.is_not(None),
                    CostEventRow.demo.is_(False),
                )
                .group_by(CostEventRow.run_id, CostEventRow.outcome)
                .order_by(func.max(CostEventRow.ts).desc())
                .limit(DROPS_IN_A_ROW)
            )
            if row is not None and row.resumed_at is not None:
                runs = runs.where(CostEventRow.ts > row.resumed_at)
            latest = list(await session.scalars(runs))
            if len(latest) < DROPS_IN_A_ROW or any(o != "dropped" for o in latest):
                return False
            await session.execute(
                insert(PostStopRow)
                .values(persona_id=persona_id, stopped_at=now)
                .on_conflict_do_update(
                    index_elements=[PostStopRow.persona_id], set_={"stopped_at": now}
                )
            )
        return True

    async def stopped(self) -> list[tuple[UUID, str, datetime]]:
        """(persona id, handle, since when) of every genial whose posts are stopped."""
        async with self._sessions() as session:
            found = await session.execute(
                select(
                    PostStopRow.persona_id, PersonaRow.handle, PostStopRow.stopped_at
                )
                .join(PersonaRow, PersonaRow.id == PostStopRow.persona_id)
                .where(PostStopRow.stopped_at.is_not(None))
                .order_by(PersonaRow.handle)
            )
            return [(p, h, at) for p, h, at in found if at is not None]

    async def resume(self, handle: str, now: datetime) -> bool:
        """Let the genial post again; drops before now don't count. False if it wasn't
        stopped (or there is no such genial)."""
        async with self._sessions.begin() as session:
            row = await session.scalar(
                select(PostStopRow)
                .join(PersonaRow, PersonaRow.id == PostStopRow.persona_id)
                .where(PersonaRow.handle == handle, PostStopRow.stopped_at.is_not(None))
                .with_for_update(of=PostStopRow)
            )
            if row is None:
                return False
            row.stopped_at, row.resumed_at = None, now
        return True
