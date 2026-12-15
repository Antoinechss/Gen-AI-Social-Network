"""The whole picture is the look uncropped; the avatar stays the square crop (handoff 2026-12-15)."""

import subprocess
from pathlib import Path

from genai_social.media.frames import _image_size, square_jpeg, whole_jpeg
from tests.music_fakes import needs_ffmpeg


def tall_png(path: Path) -> Path:
    """A 300 x 900 picture: a full-length look is much taller than wide."""
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=0x5588aa:s=300x900",
         "-frames:v", "1", "-y", str(path)],
        check=True,
    )  # fmt: skip
    return path


@needs_ffmpeg
def test_the_whole_picture_keeps_the_whole_look_and_the_avatar_is_the_square_crop(
    tmp_path: Path,
) -> None:
    source = tall_png(tmp_path / "front.png")
    whole, square = tmp_path / "whole.jpg", tmp_path / "square.jpg"
    whole.write_bytes(whole_jpeg(source, 1280))
    square.write_bytes(square_jpeg(source, 512))
    assert _image_size(whole) == (300, 900)  # nothing cut, nothing stretched
    assert _image_size(square) == (300, 300)  # a head and shoulders cut from the middle


@needs_ffmpeg
def test_a_big_picture_is_scaled_down_to_the_limit_keeping_its_shape(
    tmp_path: Path,
) -> None:
    source = tmp_path / "big.png"
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=gray:s=1000x3000",
         "-frames:v", "1", "-y", str(source)],
        check=True,
    )  # fmt: skip
    out = tmp_path / "out.jpg"
    out.write_bytes(whole_jpeg(source, 1280))
    width, height = _image_size(out)
    assert height == 1280 and abs(width / height - 1000 / 3000) < 0.01
