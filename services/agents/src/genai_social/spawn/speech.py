"""The speech of a voice clip (ADR 0051): taken out of the video as one mono mp3, the silence
cut from both ends, and measured. It works from loudness only, so it can't tell speech from
music or a second voice: the spawner's ear does that.

These functions block: callers run them in a thread.
"""

import math
import tempfile
from array import array
from collections.abc import Sequence
from itertools import pairwise
from pathlib import Path

from genai_social.media.frames import LOCAL_ONLY
from genai_social.music.audio import run_ffmpeg

RATE = 44100
HOP_S = 0.02
BELOW_LOUD_DB = 25.0
"""Anything this far under the clip's loud parts is silence."""
FLOOR_DB = -50.0
"""And anything under this is silence, however quiet the clip."""
PAD_S = 0.1
LONG_GAP_S = 0.7
"""A pause longer than this isn't speech; a shorter one is how people talk."""


def _db(samples: Sequence[int]) -> float:
    power = sum(s * s for s in samples) / len(samples)
    return 10 * math.log10(power / 32768**2) if power else -120.0


def speech_span(samples: Sequence[int], rate: int = RATE) -> tuple[float, float, float]:
    """(start, end, seconds of speech) of mono 16-bit samples: what to keep, and how much of
    it is someone speaking. No speech: the whole clip, and 0."""
    hop = int(rate * HOP_S)
    total = len(samples) / rate
    levels = [_db(samples[i : i + hop]) for i in range(0, len(samples) - hop + 1, hop)]
    if not levels:
        return 0.0, total, 0.0
    loud = sorted(levels)[int(0.95 * (len(levels) - 1))]
    threshold = max(loud - BELOW_LOUD_DB, FLOOR_DB)
    voiced = [i for i, level in enumerate(levels) if level > threshold]
    if not voiced:
        return 0.0, total, 0.0
    gaps = ((after - before - 1) * HOP_S for before, after in pairwise(voiced))
    long = sum(gap for gap in gaps if gap > LONG_GAP_S)
    speech = (voiced[-1] - voiced[0] + 1) * HOP_S - long
    start = max(0.0, voiced[0] * HOP_S - PAD_S)
    end = min(total, (voiced[-1] + 1) * HOP_S + PAD_S)
    return start, end, round(speech, 2)


def extract_speech(video: Path, out: Path) -> float:
    """Writes the clip's speech to `out` (mp3, mono) and returns its seconds. Raises
    AudioError if ffmpeg can't (a clip with no sound at all)."""
    with tempfile.TemporaryDirectory() as folder:
        raw = Path(folder) / "speech.pcm"
        run_ffmpeg(
            *LOCAL_ONLY, "-i", f"file:{video}",
            "-vn", "-ac", 1, "-ar", RATE, "-f", "s16le", raw,
        )  # fmt: skip
        samples = array("h")
        samples.frombytes(raw.read_bytes())
        start, end, seconds = speech_span(samples)
        run_ffmpeg(
            "-f", "s16le", "-ar", RATE, "-ac", 1, "-i", raw,
            "-ss", f"{start:.3f}", "-to", f"{end:.3f}",
            "-c:a", "libmp3lame", "-b:a", "192k", out,
        )  # fmt: skip
    return seconds
