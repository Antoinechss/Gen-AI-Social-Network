"""Audio helpers over ffmpeg, in plain Python (no numpy: it is not one of our dependencies).

Sizes are small (a video's 25 s, a track's 2 minutes at low rates), so loops over samples are fine.
These functions block: callers run them in a thread.
"""

import math
import re
import subprocess
from array import array
from pathlib import Path


class AudioError(RuntimeError):
    """ffmpeg or ffprobe failed, or isn't there."""


def run_ffmpeg(*args: object) -> None:
    try:
        done = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", *map(str, args)],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        raise AudioError("ffmpeg isn't installed") from None
    if done.returncode:
        raise AudioError(f"ffmpeg failed: {done.stderr[-400:].strip()}")


def probe_seconds(path: Path) -> float:
    try:
        done = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                str(path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        return float(done.stdout.strip())
    except (FileNotFoundError, ValueError):
        raise AudioError(f"can't read the length of {path.name}") from None


def has_audio(path: Path) -> bool:
    done = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a",
            "-show_entries",
            "stream=index",
            "-of",
            "csv=p=0",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return bool(done.stdout.strip())


def decode_mono(path: Path, sample_rate: int) -> array:  # type: ignore[type-arg]
    """The file's audio as mono signed 16-bit samples."""
    try:
        done = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(path),
                "-vn",
                "-ac",
                "1",
                "-ar",
                str(sample_rate),
                "-f",
                "s16le",
                "-",
            ],
            capture_output=True,
            check=False,
        )
    except FileNotFoundError:
        raise AudioError("ffmpeg isn't installed") from None
    if done.returncode:
        raise AudioError(f"ffmpeg couldn't read {path.name}")
    samples = array("h")
    samples.frombytes(done.stdout[: len(done.stdout) // 2 * 2])
    return samples


def frame_db(samples: array, sample_rate: int, hop_s: float = 0.05) -> list[float]:  # type: ignore[type-arg]
    """RMS level in dBFS of each `hop_s` frame."""
    hop = max(1, int(sample_rate * hop_s))
    out = []
    for start in range(0, len(samples) - hop + 1, hop):
        total = 0
        for x in samples[start : start + hop]:
            total += x * x
        rms = math.sqrt(total / hop) / 32768
        out.append(20 * math.log10(max(rms, 1e-6)))
    return out


def momentary_db(
    samples: array, sample_rate: int, hop_s: float = 0.05, win_s: float = 0.4
) -> list[float]:  # type: ignore[type-arg]
    """RMS level in dB over 400 ms windows (the EBU momentary window), every `hop_s`."""
    hop, win = max(1, int(sample_rate * hop_s)), int(sample_rate * win_s)
    cumulative = [0.0]
    for x in samples:
        cumulative.append(cumulative[-1] + x * x)
    out = []
    for start in range(0, len(samples) - win + 1, hop):
        power = (cumulative[start + win] - cumulative[start]) / win / 32768**2
        out.append(10 * math.log10(max(power, 1e-12)))
    return out


def lufs(path: Path, audio_filter: str = "") -> tuple[float, float]:
    """(integrated loudness in LUFS, peak in dBFS) of the file, optionally after a filter."""
    chain = (audio_filter + "," if audio_filter else "") + "ebur128=peak=true"
    try:
        done = subprocess.run(
            ["ffmpeg", "-nostats", "-i", str(path), "-af", chain, "-f", "null", "-"],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        raise AudioError("ffmpeg isn't installed") from None
    tail = done.stderr[done.stderr.rfind("Summary:") :]
    loudness, peak = (
        re.search(r"I:\s+(-?[\d.]+) LUFS", tail),
        re.search(r"Peak:\s+(-?[\d.]+) dBFS", tail),
    )
    if not loudness or not peak:
        raise AudioError(f"can't measure the loudness of {path.name}")
    return float(loudness.group(1)), float(peak.group(1))
