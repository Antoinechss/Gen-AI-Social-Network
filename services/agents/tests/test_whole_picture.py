"""The whole picture is the look uncropped; the avatar stays the square crop (handoff 2026-12-15)."""

import subprocess
from io import BytesIO
from pathlib import Path
from typing import cast

import pytest
from PIL import Image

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


def look(path: Path, size: str, head_y: int, head: int) -> Path:
    """A plain picture with a red square where the character's head is."""
    width = int(size.split("x")[0])
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=0x5588aa:s={size}",
         "-vf", f"drawbox=x={(width - head) // 2}:y={head_y}:w={head}:h={head}:color=red:t=fill",
         "-frames:v", "1", "-y", str(path)],
        check=True,
    )  # fmt: skip
    return path


def red_rows(data: bytes) -> list[int]:
    with Image.open(BytesIO(data)) as image:
        rgb = image.convert("RGB")
        middle = rgb.width // 2
        rows = []
        for y in range(rgb.height):
            red, green, _ = cast(tuple[int, int, int], rgb.getpixel((middle, y)))
            if red > 200 and green < 60:
                rows.append(y)
        return rows


@needs_ffmpeg
@pytest.mark.parametrize(
    ("size", "head_y", "head"),
    [
        ("768x1376", 140, 180),  # full length: the head near the top, small
        ("880x1168", 90, 420),  # close up: a big head
        ("768x1376", 420, 150),  # full length under a lot of sky
    ],
)
def test_a_genials_small_picture_has_the_whole_head(
    tmp_path: Path, size: str, head_y: int, head: int
) -> None:
    source = look(tmp_path / "front.png", size, head_y, head)
    width = int(size.split("x")[0])
    rows = red_rows(square_jpeg(source, 512, from_top=True))
    assert abs(len(rows) - head * 512 / width) <= 3  # none of it is cut off


@needs_ffmpeg
def test_the_center_square_cut_a_full_length_look_below_the_head(
    tmp_path: Path,
) -> None:
    source = look(tmp_path / "front.png", "768x1376", 140, 180)
    assert len(red_rows(square_jpeg(source, 512))) < 20  # the bug: only the chin
