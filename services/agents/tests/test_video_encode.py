"""Every video is encoded once for phones, after the music (ADR 0057): smaller, still alike, the
original kept, and never a lost video."""

import asyncio
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

from genai_social.db.video_encodes import EncodeRecord
from genai_social.media import encode
from genai_social.media.lighten import VideoLighter
from genai_social.media.storage import LocalMediaStorage
from genai_social.music.audio import AudioError
from tests.music_fakes import needs_ffmpeg

SETTINGS = encode.load_encode_settings()


def heavy(path: Path, seconds: int = 4) -> Path:
    """A 1080x1920 video at about 8 Mbps with sound, like what Kling returns."""
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y",
         "-f", "lavfi", "-i", f"testsrc2=s=1080x1920:r=24:d={seconds}",
         "-f", "lavfi", "-i", f"sine=f=440:sample_rate=44100:d={seconds}",
         "-c:v", "libx264", "-b:v", "8M", "-minrate", "8M", "-maxrate", "8M", "-bufsize", "16M",
         "-c:a", "aac", "-b:a", "192k", "-shortest", str(path)],
        check=True,
    )  # fmt: skip
    return path


def stream(path: Path, field: str) -> str:
    done = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", f"stream={field}", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    return done.stdout.strip()


class Store:
    def __init__(self) -> None:
        self.records: dict[str, EncodeRecord] = {}

    async def encoded_of(self, original_uri: str) -> str | None:
        record = self.records.get(original_uri)
        return record.encoded_uri if record else None

    async def add(self, record: EncodeRecord) -> None:
        self.records[record.original_uri] = record


def stored(storage: LocalMediaStorage, path: Path) -> str:
    with storage.incoming() as incoming:
        incoming.write_bytes(path.read_bytes())
        return storage.save(incoming, f"{uuid4()}.mp4")


@needs_ffmpeg
def test_a_video_comes_out_smaller_and_much_the_same(tmp_path: Path) -> None:
    source = heavy(tmp_path / "kling.mp4")
    result = encode.encode(source, tmp_path / "phone.mp4", SETTINGS)
    assert result.bytes_after < result.bytes_before * 0.5
    assert result.mbps_before > 5 and result.mbps_after < 2.6
    assert result.ssim is not None and result.ssim >= SETTINGS.min_ssim
    assert result.worth_using(SETTINGS)
    out = tmp_path / "phone.mp4"
    assert stream(out, "width") == "720" and stream(out, "codec_name") == "h264"
    assert out.read_bytes()[4:8] == b"ftyp"
    head = out.read_bytes()[:4096]
    assert (
        b"moov" in head
    )  # faststart: the index is first, so a phone can start playing at once


@needs_ffmpeg
def test_the_lighter_keeps_the_original_and_a_retried_run_gets_the_same_file(
    tmp_path: Path,
) -> None:
    storage, store = LocalMediaStorage(tmp_path / "media"), Store()
    lighter = VideoLighter(storage, store, SETTINGS)
    original = stored(storage, heavy(tmp_path / "kling.mp4"))
    new = asyncio.run(lighter.lighten(original))
    assert new != original and new in {r.encoded_uri for r in store.records.values()}
    assert storage.path(original).is_file()  # the original stays, privately
    assert (
        storage.path(new).stat().st_size < storage.path(original).stat().st_size * 0.5
    )
    assert (
        asyncio.run(lighter.lighten(original)) == new
    )  # the same, not a second encode
    assert len(list((tmp_path / "media").glob("*.mp4"))) == 2


@needs_ffmpeg
def test_a_video_that_cannot_be_encoded_or_would_not_gain_goes_out_as_it_is(
    tmp_path: Path,
) -> None:
    storage, store = LocalMediaStorage(tmp_path / "media"), Store()
    lighter = VideoLighter(storage, store, SETTINGS)
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 200)
    uri = stored(storage, broken)
    assert asyncio.run(lighter.lighten(uri)) == uri
    already = tmp_path / "small.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x568:r=10:d=2", "-c:v", "libx264", "-crf", "40", "-an", str(already)],
        check=True,
    )  # fmt: skip
    small = stored(storage, already)
    assert asyncio.run(lighter.lighten(small)) == small  # not 10% smaller: kept
    assert store.records == {}


def test_the_settings_are_the_owners() -> None:
    assert (SETTINGS.max_width_portrait, SETTINGS.preset, SETTINGS.crf) == (
        720,
        "slow",
        24,
    )
    assert (SETTINGS.maxrate_kbps, SETTINGS.audio_kbps) == (2500, 128)


def test_a_missing_file_is_a_clean_failure_for_the_command() -> None:
    with pytest.raises(AudioError):
        encode.encode(Path("/nonexistent.mp4"), Path("/nonexistent-out.mp4"), SETTINGS)


ENCODED = "media://" + "5" * 36 + ".mp4"


class FakeLighter:
    def __init__(self) -> None:
        self.seen: list[str] = []

    async def lighten(self, uri: str) -> str:
        self.seen.append(uri)
        return ENCODED


def test_a_post_video_is_encoded_last_after_the_music_and_a_photo_never() -> None:
    from dataclasses import replace

    from genai_social.agents.reasoning.context import PipelineContext
    from genai_social.agents.reasoning.pipeline import build_pipeline, run_pipeline
    from genai_social.agents.schemas.drafting import PostDraft
    from tests.helpers import EMBODIED, monologue, setup
    from tests.test_music_posting import MIXED, FakeMusic

    fakes = setup(
        EMBODIED,
        PostDraft(
            caption="c",
            narration=monologue("I took the wrong tram. I laughed."),
            duration_s=25,
        ),
    )
    music, lighter = FakeMusic(), FakeLighter()
    deps = replace(fakes.deps, music=music, lighten=lighter)
    result = asyncio.run(
        run_pipeline(build_pipeline(EMBODIED, deps), PipelineContext(persona=EMBODIED))
    )
    assert lighter.seen == [MIXED]  # what the music made is what is encoded
    assert result.context.media_uri == ENCODED  # and what is reviewed and published
