"""Real files for the tests that add narration: tiny videos and recordings made with
ffmpeg, and ways to look at the result."""

import json
import shutil
import subprocess
import wave
from pathlib import Path

import pytest

needs_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None, reason="ffmpeg isn't installed"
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
