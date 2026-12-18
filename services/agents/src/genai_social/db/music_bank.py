"""PostgresBankStore: the music bank's tracks (ADR 0057)."""

from collections import Counter
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from genai_social.db.agent_tables import MusicBankRow, MusicBankUseRow
from genai_social.db.engine import Sessions
from genai_social.music.bank import Analysis, BankTrack
from genai_social.music.bank_service import BankUseRecord
from genai_social.music.choice import BankUsed


def _track(row: MusicBankRow) -> BankTrack:
    return BankTrack(
        id=row.id, mood=row.mood, source_name=row.source_name, sha256=row.sha256,
        media_uri=row.media_uri, created_at=row.created_at, energy=row.energy,
        analysis=Analysis(
            seconds=float(row.seconds), bpm=float(row.bpm), phase_s=float(row.phase_s),
            lufs=float(row.lufs), true_peak_db=float(row.true_peak_db), bar_db=tuple(row.bar_db),
            strong=tuple((a, b) for a, b in row.strong), starts=tuple(row.starts),
        ),
    )  # fmt: skip


class PostgresBankStore:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def hashes(self) -> set[str]:
        async with self._sessions() as session:
            return set(await session.scalars(select(MusicBankRow.sha256)))

    async def tracks(self) -> list[BankTrack]:
        async with self._sessions() as session:
            rows = await session.scalars(
                select(MusicBankRow).order_by(
                    MusicBankRow.mood, MusicBankRow.source_name
                )
            )
            return [_track(r) for r in rows]

    async def counts(self) -> Counter[str]:
        return Counter(t.mood for t in await self.tracks())

    async def add(self, track: BankTrack) -> bool:
        """False if a file with this checksum is already in the bank."""
        a = track.analysis
        async with self._sessions.begin() as session:
            done = await session.execute(
                insert(MusicBankRow)
                .values(
                    id=track.id, mood=track.mood, source_name=track.source_name,
                    sha256=track.sha256, media_uri=track.media_uri,
                    seconds=Decimal(str(a.seconds)), bpm=Decimal(str(a.bpm)),
                    phase_s=Decimal(str(a.phase_s)), lufs=Decimal(str(a.lufs)),
                    true_peak_db=Decimal(str(a.true_peak_db)), bar_db=list(a.bar_db),
                    strong=[list(s) for s in a.strong], starts=list(a.starts),
                    energy=track.energy,
                )
                .on_conflict_do_nothing(index_elements=["sha256"])
                .returning(MusicBankRow.id)
            )  # fmt: skip
            return done.scalar_one_or_none() is not None

    async def set_energy(self, sha256: str, energy: str) -> bool:
        """The owner's override for a track already in the bank. False if there is none."""
        async with self._sessions.begin() as session:
            done = await session.execute(
                update(MusicBankRow)
                .where(MusicBankRow.sha256 == sha256)
                .values(energy=energy)
                .returning(MusicBankRow.id)
            )
            return done.scalar_one_or_none() is not None

    async def remove(self, track_id: UUID) -> None:
        async with self._sessions.begin() as session:
            row = await session.get(MusicBankRow, track_id)
            if row is not None:
                await session.delete(row)

    async def recent_uses(self, limit: int) -> list[BankUsed]:
        async with self._sessions() as session:
            rows = await session.execute(
                select(
                    MusicBankUseRow.track_id,
                    MusicBankUseRow.persona_id,
                    MusicBankUseRow.created_at,
                )
                .order_by(MusicBankUseRow.created_at.desc())
                .limit(limit)
            )
            return [BankUsed(t, p, c) for t, p, c in rows]

    async def use_for(self, persona_id: UUID, used_for: str) -> BankUseRecord | None:
        async with self._sessions() as session:
            row = await session.scalar(
                select(MusicBankUseRow).where(
                    MusicBankUseRow.persona_id == persona_id,
                    MusicBankUseRow.used_for == used_for,
                )
            )
            if row is None:
                return None
            return BankUseRecord(
                id=row.id, track_id=row.track_id, persona_id=row.persona_id,
                used_for=row.used_for, start_s=float(row.start_s), mixed_uri=row.mixed_uri,
                master_uri=row.master_uri, created_at=row.created_at,
            )  # fmt: skip

    async def add_use(self, use: BankUseRecord) -> bool:
        async with self._sessions.begin() as session:
            done = await session.execute(
                insert(MusicBankUseRow)
                .values(
                    id=use.id, track_id=use.track_id, persona_id=use.persona_id,
                    used_for=use.used_for, start_s=Decimal(str(round(use.start_s, 3))),
                    mixed_uri=use.mixed_uri, master_uri=use.master_uri,
                )
                .on_conflict_do_nothing(index_elements=["persona_id", "used_for"])
                .returning(MusicBankUseRow.id)
            )  # fmt: skip
            return done.scalar_one_or_none() is not None
