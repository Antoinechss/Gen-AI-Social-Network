"""Real files for the tests that draw: tiny videos, pictures and recordings made with
ffmpeg, and ways to look at what was drawn."""

import json
import shutil
import subprocess
import wave
from pathlib import Path

import pytest


def _filters() -> str:
    if shutil.which("ffmpeg") is None:
        return ""
    done = subprocess.run(
        ["ffmpeg", "-hide_banner", "-filters"],
        capture_output=True,
        text=True,
        check=False,
    )
    return done.stdout


needs_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or " drawtext " not in _filters(),
    reason="ffmpeg with drawtext isn't installed",
)


def ffmpeg(*arguments: str) -> None:
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", *arguments], check=True, capture_output=True
    )


def make_video(
    path: Path, seconds: float = 2, size: str = "72x128", audio: bool = False
) -> Path:
    arguments = [
        "-f",
        "lavfi",
        "-i",
        f"color=c=0x203040:size={size}:rate=10:d={seconds}",
    ]
    if audio:
        arguments += ["-f", "lavfi", "-i", f"sine=frequency=300:duration={seconds}"]
    arguments += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if audio:
        arguments += ["-c:a", "aac", "-shortest"]
    ffmpeg(*arguments, str(path))
    return path


def make_png(path: Path, size: str = "72x128") -> Path:
    ffmpeg(
        "-f",
        "lavfi",
        "-i",
        f"color=c=0x203040:size={size}",
        "-frames:v",
        "1",
        str(path),
    )
    return path


def make_wav(path: Path, seconds: float) -> Path:
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(8000)
        file.writeframes(b"\x00\x00" * round(8000 * seconds))
    return path


def streams(path: Path) -> dict[str, dict[str, object]]:
    """The streams of a file by kind: {"video": {...}, "audio": {...}}."""
    done = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-of",
            "json",
            "-show_streams",
            "-show_entries",
            "format=duration",
            str(path),
        ],
        capture_output=True,
        check=True,
    )
    return {s["codec_type"]: s for s in json.loads(done.stdout)["streams"]}


def duration(path: Path) -> float:
    done = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-of",
            "json",
            "-show_entries",
            "format=duration",
            str(path),
        ],
        capture_output=True,
        check=True,
    )
    return float(json.loads(done.stdout)["format"]["duration"])


def frame(path: Path, seconds: float = 0.0) -> bytes:
    """One frame as raw RGB bytes."""
    done = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-ss",
            str(seconds),
            "-i",
            str(path),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
    )
    return done.stdout


def pixel(data: bytes, width: int, x: int, y: int) -> tuple[int, int, int]:
    start = (y * width + x) * 3
    return data[start], data[start + 1], data[start + 2]


def differs(a: bytes, b: bytes, share: float = 0.002) -> bool:
    """Whether at least `share` of the pixels are different."""
    changed = sum(1 for i in range(0, len(a), 3) if a[i : i + 3] != b[i : i + 3])
    return changed / (len(a) / 3) >= share
