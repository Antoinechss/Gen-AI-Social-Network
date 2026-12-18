"""The rotating pool and the service that puts music under a video (ADR 0046).

Per genial: long tracks from the music model, each cut into beat-aligned windows; a window is used
for ONE video and then retired. A new track is made when `videos_per_track` windows were used since
the last one, or when no window of the length needed is left, matched to the video's story mood.
The mix is local; if it fails its QA the window is retired as `failed` and another is tried. The
video without music (the master) is always kept.
"""

import asyncio
import logging
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from uuid import UUID, uuid4

from genai_social.agents.schemas.persona import Persona
from genai_social.media.storage import MediaStorage
from genai_social.music import mixer, windows
from genai_social.music.audio import AudioError, probe_seconds, run_ffmpeg
from genai_social.music.config import MusicConfig
from genai_social.music.sound import card_for, default_family, music_prompt

logger = logging.getLogger(__name__)


class MusicFailed(Exception):
    """No music that passes its QA could be put under the video. Nothing is published
    without music: the caller fails the step (the activity is retried, which tries another
    window; the video is not made again)."""


@dataclass(frozen=True)
class Track:
    id: UUID
    persona_id: UUID
    media_uri: str
    seconds: float
    bpm: float
    phase_s: float
    bar_db: tuple[float, ...]
    mood: str
    family: str
    created_at: datetime

    @property
    def info(self) -> windows.TrackInfo:
        return windows.TrackInfo(self.seconds, self.bpm, self.phase_s, self.bar_db)


@dataclass(frozen=True)
class WindowUse:
    id: UUID
    track_id: UUID
    persona_id: UUID
    start_s: float
    length_s: float
    state: str
    """`used` or `failed`: either way the stretch is retired."""
    used_for: str | None
    mixed_uri: str | None
    master_uri: str | None
    created_at: datetime


class MusicStore(Protocol):
    async def tracks(self, persona_id: UUID) -> list[Track]:
        """The genial's tracks, newest first."""
        ...

    async def uses(self, persona_id: UUID) -> list[WindowUse]: ...

    async def add_track(self, track: Track) -> None: ...

    async def use_for(self, persona_id: UUID, used_for: str) -> WindowUse | None:
        """The window a run used, if it did (a retried run gets its mix again)."""
        ...

    async def add_use(self, use: WindowUse) -> bool:
        """False if this stretch of the track is already recorded."""
        ...


class MusicGenerator(Protocol):
    async def track(self, persona: Persona, prompt: str, key: str) -> str:
        """Makes one track (a paid call, through PaidCalls) and returns our `media://` URI."""
        ...


@dataclass(frozen=True)
class MixRequest:
    persona: Persona
    video_uri: str
    shots: tuple[mixer.Shot, ...]
    """As planned: where each shot starts, how long, and whether anyone speaks in it."""
    speaks: bool
    mood: str
    work_key: str
    """The run (a workflow run's key, or a spawn's): the same run gets the same mix again."""
    bank_mood: str | None = None
    """The mood of the bank's moods (ADR 0057) that fits this video; None: from `mood`'s story beat."""
    bank_energy: str | None = None
    """calm, medium or high (the plan's); None for every energy."""


@dataclass(frozen=True)
class MixedVideo:
    uri: str
    master_uri: str
    track_id: UUID
    window_start_s: float
    report: mixer.MixReport = field(
        default_factory=lambda: mixer.MixReport(ok=True, gate="")
    )


class MusicService(Protocol):
    async def add_music(self, request: MixRequest) -> MixedVideo:
        """Raises MusicFailed."""
        ...


class PoolMusicService:
    def __init__(
        self,
        *,
        config: MusicConfig,
        store: MusicStore,
        generator: MusicGenerator,
        storage: MediaStorage,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._config = config
        self._store = store
        self._generator = generator
        self._storage = storage
        self._clock = clock

    async def add_music(self, request: MixRequest) -> MixedVideo:
        persona_id = request.persona.core.id
        done = await self._store.use_for(persona_id, request.work_key)
        if done and done.mixed_uri and done.master_uri:
            return MixedVideo(
                done.mixed_uri, done.master_uri, done.track_id, done.start_s
            )
        video = await asyncio.to_thread(self._storage.path, request.video_uri)
        seconds = await asyncio.to_thread(probe_seconds, video)
        need = seconds + self._config.pool.margin_s
        failures: list[str] = []
        for _ in range(self._config.pool.attempts):
            track, window = await self._window(request, need)
            outcome = await self._try(request, video, track, window)
            if isinstance(outcome, MixedVideo):
                return outcome
            failures = outcome
        raise MusicFailed("the music didn't pass its QA: " + "; ".join(failures))

    # --- Which window ---

    async def _window(
        self, request: MixRequest, need: float
    ) -> tuple[Track, windows.Window]:
        persona = request.persona
        pool = self._config.pool
        tracks = await self._store.tracks(persona.core.id)
        uses = await self._store.uses(persona.core.id)
        active = tracks[: pool.active_tracks]
        since_newest = sum(
            1
            for u in uses
            if u.state == "used" and tracks and u.created_at >= tracks[0].created_at
        )
        if (
            active
            and since_newest < pool.videos_per_track
            and (found := self._find(active, uses, need, request.mood))
        ):
            return found
        track = await self._new_track(request)
        found = self._find([track], uses, need, request.mood)
        if found is None:
            raise MusicFailed("a new track has no window long enough for the video")
        return found

    def _find(
        self, tracks: list[Track], uses: list[WindowUse], need: float, mood: str
    ) -> tuple[Track, windows.Window] | None:
        """The steadiest free window; a track of the video's mood first, then the newest."""
        ordered = sorted(
            tracks, key=lambda t: (t.mood != mood, -t.created_at.timestamp())
        )
        for track in ordered:
            taken = [
                (u.start_s, u.start_s + u.length_s)
                for u in uses
                if u.track_id == track.id
            ]
            free = windows.free_spans(track.seconds, taken, shortest=need)
            window = windows.pick_window(
                track.info,
                need,
                free,
                max_spread_db=self._config.pool.max_bar_spread_db,
            )
            if window is not None:
                return track, window
        return None

    async def _new_track(self, request: MixRequest) -> Track:
        persona = request.persona
        card = persona.module.sound or card_for(
            persona.core.handle,
            default_family(persona.core.handle, self._config),
            self._config,
        )
        prompt = music_prompt(card, request.mood, self._config)
        uri = await self._generator.track(persona, prompt, f"{request.work_key}/track")
        path = await asyncio.to_thread(self._storage.path, uri)
        info = await asyncio.to_thread(windows.analyse, path)
        if info.seconds < self._config.pool.min_track_s:
            raise MusicFailed(f"the track is only {info.seconds:.0f} s long")
        track = Track(
            id=uuid4(), persona_id=persona.core.id, media_uri=uri, seconds=info.seconds, bpm=info.bpm,
            phase_s=info.phase_s, bar_db=info.bar_db, mood=request.mood, family=card.family, created_at=self._clock(),
        )  # fmt: skip
        await self._store.add_track(track)
        logger.info(
            "@%s: a new %s track, %.0f s, %.0f BPM",
            persona.core.handle,
            request.mood,
            info.seconds,
            info.bpm,
        )
        return track

    # --- Cut, mix, keep ---

    async def _try(
        self, request: MixRequest, video: Path, track: Track, window: windows.Window
    ) -> MixedVideo | list[str]:
        """The video mixed with this window and saved, or why the mix was refused (the window
        is then retired as failed)."""
        persona_id = request.persona.core.id
        with tempfile.TemporaryDirectory(prefix="music-window-") as folder:
            clip = Path(folder) / "window.wav"
            source = await asyncio.to_thread(self._storage.path, track.media_uri)
            await asyncio.to_thread(
                run_ffmpeg,
                "-ss",
                f"{window.start_s:.3f}",
                "-t",
                f"{window.length_s:.3f}",
                "-i",
                source,
                "-ar",
                44100,
                "-ac",
                2,
                clip,
            )
            with self._storage.incoming() as out:
                try:
                    report = await asyncio.to_thread(
                        mixer.mix,
                        video,
                        clip,
                        out,
                        shots=request.shots,
                        speaks=request.speaks,
                        config=self._config,
                    )
                except AudioError as exc:
                    raise MusicFailed(str(exc)) from None
                base = WindowUse(
                    id=uuid4(), track_id=track.id, persona_id=persona_id, start_s=window.start_s,
                    length_s=window.length_s, state="failed", used_for=None, mixed_uri=None,
                    master_uri=None, created_at=self._clock(),
                )  # fmt: skip
                if not report.ok:
                    await self._store.add_use(base)
                    logger.warning(
                        "music mix refused (%s): %s",
                        report.gate,
                        "; ".join(report.failures()),
                    )
                    return report.failures()
                mixed_uri = await asyncio.to_thread(
                    self._storage.save, out, f"{uuid4()}.mp4"
                )
        master_uri = await self._keep_master(video)
        use = WindowUse(
            **{
                **base.__dict__,
                "state": "used",
                "used_for": request.work_key,
                "mixed_uri": mixed_uri,
                "master_uri": master_uri,
            }
        )
        if not await self._store.add_use(use):
            raise MusicFailed("this stretch of the track was taken meanwhile")
        return MixedVideo(mixed_uri, master_uri, track.id, window.start_s, report)

    async def _keep_master(self, video: Path) -> str:
        with self._storage.incoming() as copy:
            await asyncio.to_thread(copy.write_bytes, video.read_bytes())
            return await asyncio.to_thread(self._storage.save, copy, f"{uuid4()}.mp4")
