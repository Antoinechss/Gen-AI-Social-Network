"""The raw look code puts on generated media (ADR 0033): local, subtle, repeatable."""

import asyncio
import shutil
import subprocess
from pathlib import Path
from uuid import UUID

import pytest
from PIL import Image

from genai_social.media.frames import FfmpegFrames, file_info
from genai_social.media.raw_look import look_for, roughen_image

ONE, OTHER = UUID(int=1), UUID(int=2)


def picture(path: Path) -> Path:
    image = Image.new("RGB", (120, 160), (200, 90, 40))
    image.paste((20, 40, 220), (30, 40, 90, 120))
    image.save(path)
    return path


def test_a_picture_changes_a_little_and_keeps_its_size_and_format(
    tmp_path: Path,
) -> None:
    path = picture(tmp_path / "a.png")
    before = Image.open(path).convert("RGB")
    roughen_image(path, ONE)
    after = Image.open(path)
    assert (after.format, after.size) == ("PNG", (120, 160))
    pairs = zip(before.tobytes(), after.convert("RGB").tobytes(), strict=True)
    moved = [abs(a - b) for a, b in pairs]
    assert 0 < sum(moved) / len(moved) < 30  # visible, not another picture


def test_the_same_genial_and_file_give_the_same_result(tmp_path: Path) -> None:
    first, again, other = (picture(tmp_path / f"{n}.png") for n in "abc")
    roughen_image(first, ONE)
    roughen_image(again, ONE)
    roughen_image(other, OTHER)
    assert first.read_bytes() == again.read_bytes() != other.read_bytes()


def test_the_camera_is_the_genials_and_the_framing_the_shots() -> None:
    a, b = look_for(ONE, b"one shot"), look_for(ONE, b"another")
    assert (a.grain, a.contrast, a.blur) == (b.grain, b.contrast, b.blur)
    assert (a.tilt, a.noise_seed) != (b.tilt, b.noise_seed)
    assert abs(a.tilt) <= 1.2 and a.crop <= 0.06 and a.saturation >= 0.84


def test_a_file_that_cannot_be_processed_is_kept_as_it_was(tmp_path: Path) -> None:
    path = tmp_path / "broken.png"
    path.write_bytes(b"not a picture")
    asyncio.run(FfmpegFrames().roughen(path, False, ONE))
    assert path.read_bytes() == b"not a picture"


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_a_video_keeps_its_size_length_and_sound(tmp_path: Path) -> None:
    path = tmp_path / "clip.mp4"
    subprocess.run(
        (
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=144x256:r=12",
            "-f", "lavfi", "-i", "sine", "-t", "1", "-pix_fmt", "yuv420p",
            "-c:a", "aac", str(path),
        ),
        check=True,
    )  # fmt: skip
    before = path.read_bytes()
    asyncio.run(FfmpegFrames().roughen(path, True, ONE))
    info = file_info(path)
    assert path.read_bytes() != before
    assert (info.width, info.height, info.has_audio) == (144, 256, True)
    assert list(tmp_path.iterdir()) == [path]  # nothing left behind
