"""Music from the bank under a video (ADR 0057): the choice, the mix, and what was used.

`BankMusicService` is the `MusicService` the posts and the spawn intro already call. When the
bank has nothing to give (it is empty) `BankFirstMusic` hands the video to the generated pool
(ADR 0046), if there is one: that is what GENAI_MUSIC_SOURCE=bank does until the bank is
imported. A mix the QA refuses is mixed again with the music further under the voice
(`[bank.mix] retries`), then with another track; if all fail, MusicFailed, and the caller
publishes the video without music.
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from uuid import UUID, uuid4

from genai_social.media.storage import MediaStorage
from genai_social.music import bankmix, choice
from genai_social.music.audio import AudioError, probe_seconds
from genai_social.music.bank import BankTrack
from genai_social.music.config import MusicConfig
from genai_social.music.mixer import Shot
from genai_social.music.service import MixedVideo, MixRequest, MusicFailed, MusicService

logger = logging.getLogger(__name__)

ATTEMPTS = 3
"""Tracks tried for one video, each with the retries."""
TIMELINE_EXTRA_S = 0.9


class BankEmpty(MusicFailed):
    """There is no track in the bank."""


@dataclass(frozen=True)
class BankUseRecord:
    id: UUID
    track_id: UUID
    persona_id: UUID
    used_for: str
    start_s: float
    mixed_uri: str | None
    master_uri: str | None
    created_at: datetime


class BankStore(Protocol):
    async def tracks(self) -> list[BankTrack]: ...

    async def recent_uses(self, limit: int) -> list[choice.BankUsed]:
        """The newest uses of any genial, and every use of this size or more recent."""
        ...

    async def use_for(self, persona_id: UUID, used_for: str) -> BankUseRecord | None:
        """The use a run made (a retried run gets its mix again)."""
        ...

    async def add_use(self, use: BankUseRecord) -> bool:
        """False if the run already has one."""
        ...


def timeline(shots: tuple[Shot, ...], duration: float) -> list[tuple[float, float]]:
    return [
        (s.start_s + 0.05, min(duration, s.start_s + s.length_s + TIMELINE_EXTRA_S))
        for s in shots
        if s.speaks
    ]


class BankMusicService:
    def __init__(
        self,
        *,
        config: MusicConfig,
        store: BankStore,
        storage: MediaStorage,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._config = config
        self._store = store
        self._storage = storage
        self._clock = clock

    async def add_music(self, request: MixRequest) -> MixedVideo:
        persona_id = request.persona.core.id
        done = await self._store.use_for(persona_id, request.work_key)
        if done and done.mixed_uri and done.master_uri:
            return MixedVideo(
                done.mixed_uri, done.master_uri, done.track_id, done.start_s
            )
        tracks = await self._store.tracks()
        if not tracks:
            raise BankEmpty("the music bank is empty")
        bank = self._config.bank
        uses = await self._store.recent_uses(max(bank.own_recent * 20, 200))
        video = await asyncio.to_thread(self._storage.path, request.video_uri)
        skip: set[UUID] = set()
        failures: list[str] = []
        for _ in range(ATTEMPTS):
            chosen = choice.choose(
                tracks, uses, persona_id=persona_id, mood=request.bank_mood or bank.intro_mood,
                work_key=request.work_key, config=bank, skip=skip, energy=request.bank_energy,
            )  # fmt: skip
            if chosen is None:
                break
            skip.add(chosen.track.id)
            if chosen.note:
                logger.info("music choice: %s", chosen.note)
            outcome = await self._try(request, video, chosen.track)
            if isinstance(outcome, MixedVideo):
                return outcome
            failures += outcome
        raise MusicFailed("the music didn't pass its QA: " + "; ".join(failures))

    async def _try(
        self, request: MixRequest, video: Path, track: BankTrack
    ) -> MixedVideo | list[str]:
        bank = self._config.bank
        source = await asyncio.to_thread(self._storage.path, track.media_uri)
        seconds = await asyncio.to_thread(probe_seconds, video)
        cuts = tuple(s.start_s for s in request.shots if s.start_s > 0.05)
        plan = timeline(request.shots, seconds)
        report = None
        with self._storage.incoming() as out:
            for extra in (0.0, *bank.mix.retries):
                try:
                    report = await asyncio.to_thread(
                        bankmix.mix_bank, video, source, out, track=track.analysis, cuts=cuts,
                        timeline=plan, speaks=request.speaks, config=bank, extra_duck_db=extra,
                    )  # fmt: skip
                except AudioError as exc:
                    logger.warning(
                        "music mix with %s failed: %s", track.source_name, exc
                    )
                    return [str(exc)]
                if report.ok or not request.speaks:
                    break
            assert report is not None
            if not report.ok:
                logger.warning(
                    "music mix refused (%s, %s): %s",
                    track.source_name, report.gate, "; ".join(report.failures()),
                )  # fmt: skip
                return report.failures()
            mixed_uri = await asyncio.to_thread(
                self._storage.save, out, f"{uuid4()}.mp4"
            )
        master_uri = await self._keep_master(video)
        use = BankUseRecord(
            id=uuid4(), track_id=track.id, persona_id=request.persona.core.id,
            used_for=request.work_key, start_s=report.music_start_s or 0.0,
            mixed_uri=mixed_uri, master_uri=master_uri, created_at=self._clock(),
        )  # fmt: skip
        if not await self._store.add_use(use):
            raise MusicFailed("this run already used a track")
        logger.info(
            "music: %s under the video from %.1f s of the track%s%s",
            track.source_name, use.start_s,
            f", a strong bar on the cut at {report.cut_s:.1f} s" if report.cut_s is not None else "",
            f", {report.bed_below_voice_db:.0f} dB under the voice with {report.dips} dip(s)"
            if report.bed_below_voice_db is not None else "",
        )  # fmt: skip
        return MixedVideo(mixed_uri, master_uri, track.id, use.start_s, report)

    async def _keep_master(self, video: Path) -> str:
        with self._storage.incoming() as copy:
            await asyncio.to_thread(copy.write_bytes, video.read_bytes())
            return await asyncio.to_thread(self._storage.save, copy, f"{uuid4()}.mp4")


class BankFirstMusic:
    """The bank, and the generated pool only while the bank is empty."""

    def __init__(self, bank: BankMusicService, fallback: MusicService | None) -> None:
        self._bank = bank
        self._fallback = fallback

    async def add_music(self, request: MixRequest) -> MixedVideo:
        try:
            return await self._bank.add_music(request)
        except BankEmpty:
            if self._fallback is None:
                raise
            logger.info("the music bank is empty: the generated music is used")
            return await self._fallback.add_music(request)
