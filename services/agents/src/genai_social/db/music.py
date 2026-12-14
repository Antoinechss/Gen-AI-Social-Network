"""PostgresMusicStore: a genial's pool of music tracks and the windows already used (ADR 0046)."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from genai_social.db.agent_tables import MusicTrackRow, MusicWindowRow
from genai_social.db.engine import Sessions
from genai_social.music.service import Track, WindowUse


def _use(row: MusicWindowRow) -> WindowUse:
    return WindowUse(
        id=row.id, track_id=row.track_id, persona_id=row.persona_id, start_s=float(row.start_s),
        length_s=float(row.length_s), state=row.state, used_for=row.used_for, mixed_uri=row.mixed_uri,
        master_uri=row.master_uri, created_at=row.created_at,
    )  # fmt: skip


class PostgresMusicStore:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def tracks(self, persona_id: UUID) -> list[Track]:
        async with self._sessions() as session:
            rows = await session.scalars(
                select(MusicTrackRow)
                .where(MusicTrackRow.persona_id == persona_id)
                .order_by(MusicTrackRow.created_at.desc(), MusicTrackRow.id)
            )
            return [
                Track(
                    id=r.id, persona_id=r.persona_id, media_uri=r.media_uri, seconds=float(r.seconds),
                    bpm=float(r.bpm), phase_s=float(r.phase_s), bar_db=tuple(r.bar_db), mood=r.mood,
                    family=r.family, created_at=r.created_at,
                )
                for r in rows
            ]  # fmt: skip

    async def uses(self, persona_id: UUID) -> list[WindowUse]:
        async with self._sessions() as session:
            rows = await session.scalars(
                select(MusicWindowRow)
                .where(MusicWindowRow.persona_id == persona_id)
                .order_by(MusicWindowRow.created_at)
            )
            return [_use(r) for r in rows]

    async def add_track(self, track: Track) -> None:
        async with self._sessions.begin() as session:
            session.add(
                MusicTrackRow(
                    id=track.id, persona_id=track.persona_id, media_uri=track.media_uri,
                    seconds=Decimal(str(round(track.seconds, 2))), bpm=Decimal(str(round(track.bpm, 2))),
                    phase_s=Decimal(str(round(track.phase_s, 3))), bar_db=[round(b, 2) for b in track.bar_db],
                    mood=track.mood, family=track.family, created_at=track.created_at,
                )
            )  # fmt: skip

    async def use_for(self, persona_id: UUID, used_for: str) -> WindowUse | None:
        async with self._sessions() as session:
            row = await session.scalar(
                select(MusicWindowRow).where(
                    MusicWindowRow.persona_id == persona_id,
                    MusicWindowRow.used_for == used_for,
                    MusicWindowRow.state == "used",
                )
            )
            return _use(row) if row else None

    async def add_use(self, use: WindowUse) -> bool:
        async with self._sessions.begin() as session:
            added = await session.scalar(
                insert(MusicWindowRow)
                .values(
                    id=use.id, track_id=use.track_id, persona_id=use.persona_id,
                    start_s=Decimal(str(round(use.start_s, 3))), length_s=Decimal(str(round(use.length_s, 3))),
                    state=use.state, used_for=use.used_for, mixed_uri=use.mixed_uri, master_uri=use.master_uri,
                    created_at=use.created_at,
                )
                .on_conflict_do_nothing()
                .returning(MusicWindowRow.id)
            )  # fmt: skip
            return added is not None
