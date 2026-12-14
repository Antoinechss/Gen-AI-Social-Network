"""The rotating pool: windows used once and retired, a new track every few videos, the master kept,
and a run that is retried getting the same mix (ADR 0046). Real ffmpeg, synthetic audio, no model."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from genai_social.media.storage import LocalMediaStorage
from genai_social.music.config import load_music_config
from genai_social.music.mixer import Shot
from genai_social.music.service import MixRequest, MusicFailed, PoolMusicService
from tests.factories import embodied_module, make_persona
from tests.music_fakes import FakeGenerator, FakeStore, make_video, needs_ffmpeg

pytestmark = needs_ffmpeg
CONFIG = load_music_config()
SHOTS = (Shot(0, 5, True), Shot(5, 5, True), Shot(10, 5, False))


class Lab:
    def __init__(self, folder: Path, config=CONFIG, *, track_s: float = 70.0) -> None:  # type: ignore[no-untyped-def]
        self.folder = folder
        self.storage = LocalMediaStorage(folder / "media")
        self.store = FakeStore()
        self.generator = FakeGenerator(self.storage, folder, track_s)
        self.persona = make_persona(embodied_module())
        self.now = datetime(2026, 12, 14, 12, tzinfo=UTC)
        self.service = PoolMusicService(
            config=config,
            store=self.store,
            generator=self.generator,
            storage=self.storage,
            clock=self.clock,
        )
        self.n = 0

    def clock(self) -> datetime:
        self.now += timedelta(seconds=1)
        return self.now

    def video(self) -> str:
        self.n += 1
        path = make_video(self.folder / f"v{self.n}.mp4", 15, [(0.0, 8.0)])
        with self.storage.incoming() as incoming:
            incoming.write_bytes(path.read_bytes())
            return self.storage.save(incoming, f"{uuid4()}.mp4")

    def request(
        self, key: str, mood: str = "playful", uri: str | None = None
    ) -> MixRequest:
        return MixRequest(
            persona=self.persona,
            video_uri=uri or self.video(),
            shots=SHOTS,
            speaks=True,
            mood=mood,
            work_key=key,
        )

    def add(self, key: str, mood: str = "playful"):  # type: ignore[no-untyped-def]
        return asyncio.run(self.service.add_music(self.request(key, mood)))


def test_the_first_video_makes_a_track_and_keeps_both_versions(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    mixed = lab.add("run-1")
    assert len(lab.generator.prompts) == 1 and "playful" in lab.generator.prompts[0]
    assert (
        mixed.uri != mixed.master_uri
        and mixed.uri.endswith(".mp4")
        and mixed.master_uri.endswith(".mp4")
    )
    assert (
        lab.storage.path(mixed.uri).stat().st_size > 0
        and lab.storage.path(mixed.master_uri).stat().st_size > 0
    )
    [use] = asyncio.run(lab.store.uses(lab.persona.core.id))
    assert (use.state, use.used_for, use.mixed_uri, use.master_uri) == (
        "used",
        "run-1",
        mixed.uri,
        mixed.master_uri,
    )


def test_the_same_run_gets_the_same_mix_and_nothing_is_made_again(
    tmp_path: Path,
) -> None:
    lab = Lab(tmp_path)
    video = lab.video()
    first = asyncio.run(lab.service.add_music(lab.request("run-1", uri=video)))
    again = asyncio.run(lab.service.add_music(lab.request("run-1", uri=video)))
    assert again.uri == first.uri and again.master_uri == first.master_uri
    assert (
        len(lab.generator.prompts) == 1
        and len(asyncio.run(lab.store.uses(lab.persona.core.id))) == 1
    )


def test_a_window_is_used_once_and_then_retired(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    first, second = lab.add("run-1"), lab.add("run-2")
    assert len(lab.generator.prompts) == 1  # the second video came from the same track
    a, b = sorted([first.window_start_s, second.window_start_s])
    assert b - a >= 15.5 - 0.01  # never the same stretch, never overlapping
    assert first.uri != second.uri


def test_a_new_track_is_made_every_few_videos(tmp_path: Path) -> None:
    lab = Lab(tmp_path, track_s=100)  # room for many windows: the cadence decides
    for n in range(CONFIG.pool.videos_per_track):
        lab.add(f"run-{n}")
    assert len(lab.generator.prompts) == 1
    lab.add(
        "run-next", mood="calm"
    )  # the pool has windows left, but the cadence asks for a new track
    assert len(lab.generator.prompts) == 2
    assert "calm" in lab.generator.prompts[1]
    tracks = asyncio.run(lab.store.tracks(lab.persona.core.id))
    assert [t.mood for t in tracks] == ["calm", "playful"]  # newest first


def test_a_new_track_is_made_when_no_window_is_left(tmp_path: Path) -> None:
    lab = Lab(tmp_path, track_s=36)  # room for two windows of 15.5 s
    lab.add("run-1"), lab.add("run-2")
    assert len(lab.generator.prompts) == 1
    lab.add("run-3")  # nothing long enough is left in the first track
    assert len(lab.generator.prompts) == 2


def test_a_mix_that_fails_its_qa_retires_the_windows_and_is_never_used(
    tmp_path: Path,
) -> None:
    weak = CONFIG.model_copy(
        update={"mix": CONFIG.mix.model_copy(update={"duck_db": 2.0})}
    )
    lab = Lab(tmp_path, weak, track_s=100)
    with pytest.raises(MusicFailed, match="QA"):
        lab.add("run-1")
    uses = asyncio.run(lab.store.uses(lab.persona.core.id))
    assert len(uses) == weak.pool.attempts and all(u.state == "failed" for u in uses)
    assert len({u.start_s for u in uses}) == len(
        uses
    )  # each attempt tried another window
    assert (
        asyncio.run(lab.store.use_for(lab.persona.core.id, "run-1")) is None
    )  # nothing was used
