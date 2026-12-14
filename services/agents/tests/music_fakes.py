"""Synthetic audio and an in-memory pool store for the music tests: no model is ever called."""

import asyncio
import math
import shutil
import struct
import subprocess
import wave
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from genai_social.agents.schemas.persona import Persona
from genai_social.media.storage import MediaStorage
from genai_social.music.service import Track, WindowUse

needs_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="needs ffmpeg and ffprobe",
)


def make_track(
    path: Path, seconds: float, bpm: float = 120.0, rate: int = 22050
) -> Path:
    """A steady kick on every beat over a soft pad, as a WAV file."""
    beat = 60.0 / bpm
    frames = bytearray()
    for n in range(int(seconds * rate)):
        t = n / rate
        since = t % beat
        kick = 0.7 * math.sin(2 * math.pi * 55 * since) * math.exp(-since * 28)
        pad = 0.05 * math.sin(2 * math.pi * 220 * t)
        frames += struct.pack("<h", int(max(-1.0, min(1.0, kick + pad)) * 30000))
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(bytes(frames))
    return path


def make_video(
    path: Path,
    seconds: float,
    speech: Sequence[tuple[float, float]] = ((0.0, 8.0),),
    *,
    audio: bool = True,
) -> Path:
    """A small black video whose audio is a 300 Hz tone while `speech` says so (about -20 dBFS),
    and digital silence otherwise: the voice of the test."""
    on = "+".join(f"between(t\\,{a}\\,{b})" for a, b in speech) or "0"
    inputs = ["-f", "lavfi", "-i", f"color=c=black:s=64x64:r=10:d={seconds}"]
    if audio:
        inputs += [
            "-f",
            "lavfi",
            "-i",
            f"sine=f=300:sample_rate=44100:d={seconds},volume='2.5*({on})':eval=frame",
        ]
    done = subprocess.run(
        ["ffmpeg", "-v", "error", "-y", *inputs, "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", *(["-c:a", "aac"] if audio else ["-an"]), "-shortest", str(path)],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    return path


class FakeStore:
    """The pool's store, in memory."""

    def __init__(self) -> None:
        self._tracks: list[Track] = []
        self._uses: list[WindowUse] = []

    async def tracks(self, persona_id: UUID) -> list[Track]:
        return sorted(
            (t for t in self._tracks if t.persona_id == persona_id),
            key=lambda t: t.created_at,
            reverse=True,
        )

    async def uses(self, persona_id: UUID) -> list[WindowUse]:
        return [u for u in self._uses if u.persona_id == persona_id]

    async def add_track(self, track: Track) -> None:
        self._tracks.append(track)

    async def use_for(self, persona_id: UUID, used_for: str) -> WindowUse | None:
        return next(
            (
                u
                for u in self._uses
                if u.persona_id == persona_id
                and u.used_for == used_for
                and u.state == "used"
            ),
            None,
        )

    async def add_use(self, use: WindowUse) -> bool:
        if any(
            u.track_id == use.track_id and u.start_s == use.start_s for u in self._uses
        ):
            return False
        self._uses.append(replace(use))
        return True


class FakeGenerator:
    """The music model: writes a synthetic track into our storage, and counts the calls."""

    def __init__(
        self, storage: MediaStorage, folder: Path, seconds: float = 70.0
    ) -> None:
        self._storage, self._folder, self._seconds = storage, folder, seconds
        self.prompts: list[str] = []
        self.keys: list[str] = []

    async def track(self, persona: Persona, prompt: str, key: str) -> str:
        self.prompts.append(prompt)
        self.keys.append(key)
        wav = make_track(self._folder / f"track{len(self.prompts)}.wav", self._seconds)
        mp3 = self._folder / f"track{len(self.prompts)}.mp3"
        done = await asyncio.to_thread(
            subprocess.run,
            ["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-ar", "44100", str(mp3)],
            capture_output=True,
            check=False,
        )
        assert done.returncode == 0
        with self._storage.incoming() as incoming:
            incoming.write_bytes(mp3.read_bytes())
            return self._storage.save(incoming, f"{uuid4()}.mp3")
