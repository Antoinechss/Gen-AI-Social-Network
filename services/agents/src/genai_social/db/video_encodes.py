"""PostgresEncodes: which videos were encoded for phones, and what they became (ADR 0057)."""

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from genai_social.db.agent_tables import VideoEncodeRow
from genai_social.db.engine import Sessions


@dataclass(frozen=True)
class EncodeRecord:
    original_uri: str
    encoded_uri: str
    bytes_before: int
    bytes_after: int
    ssim: float | None


class PostgresEncodes:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def encoded_of(self, original_uri: str) -> str | None:
        async with self._sessions() as session:
            return await session.scalar(
                select(VideoEncodeRow.encoded_uri).where(
                    VideoEncodeRow.original_uri == original_uri
                )
            )

    async def is_encoded(self, uri: str) -> bool:
        """True if `uri` is a file an encode made, or one that was encoded already."""
        async with self._sessions() as session:
            return bool(
                await session.scalar(
                    select(VideoEncodeRow.original_uri).where(
                        (VideoEncodeRow.encoded_uri == uri)
                        | (VideoEncodeRow.original_uri == uri)
                    )
                )
            )

    async def add(self, record: EncodeRecord) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                insert(VideoEncodeRow)
                .values(
                    original_uri=record.original_uri, encoded_uri=record.encoded_uri,
                    bytes_before=record.bytes_before, bytes_after=record.bytes_after,
                    ssim=None if record.ssim is None else Decimal(str(round(record.ssim, 4))),
                )
                .on_conflict_do_nothing(index_elements=["original_uri"])
            )  # fmt: skip
