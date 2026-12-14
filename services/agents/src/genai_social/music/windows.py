"""Beat-aligned windows of a long track: its tempo and beat grid, and where a window of a given
length can start so that it is steady and begins on a beat.

Plain Python on a low-rate mono decode: a track is two minutes, and this runs once per track.
"""

import math
from dataclasses import dataclass
from pathlib import Path

from genai_social.music.audio import decode_mono, probe_seconds

RATE = 11025
HOP = 64
"""Samples per analysis frame: about 5.8 ms."""
BPM_LOW, BPM_HIGH = 80, 150
ANALYSED_S = 60
"""The tempo is read from the first minute: a track's groove doesn't change."""


@dataclass(frozen=True)
class TrackInfo:
    seconds: float
    bpm: float
    phase_s: float
    """Where the first beat falls."""
    bar_db: tuple[float, ...]
    """The level of each bar (4 beats), from the first beat, in dB."""

    @property
    def beat_s(self) -> float:
        return 60.0 / self.bpm

    @property
    def bar_s(self) -> float:
        return self.beat_s * 4


@dataclass(frozen=True)
class Window:
    start_s: float
    length_s: float

    @property
    def end_s(self) -> float:
        return self.start_s + self.length_s


def _onsets(samples: list[int] | object) -> list[float]:
    """How much the low end of each frame jumps up from the one before (a kick drum)."""
    low, previous, flux, energy_before = 0.0, 1e-9, [], 1e-9
    n = len(samples) // HOP  # type: ignore[arg-type]
    smoothing = 0.06  # a one-pole low-pass, about 60 to 150 Hz at this rate
    for frame in range(n):
        total = 0.0
        for x in samples[frame * HOP : (frame + 1) * HOP]:  # type: ignore[index]
            low += smoothing * (x - low)
            total += low * low
        energy = math.log1p(total / HOP / 1e4)
        flux.append(max(0.0, energy - energy_before))
        energy_before = energy
        previous = energy
    del previous
    mean = sum(flux) / max(len(flux), 1)
    return [f - mean for f in flux]


def analyse(path: Path) -> TrackInfo:
    """The track's length, tempo (80 to 150 BPM), first beat and the level of each bar."""
    samples = decode_mono(path, RATE)
    seconds = len(samples) / RATE
    flux = _onsets(samples)
    fps = RATE / HOP
    head = flux[: int(fps * ANALYSED_S)]
    low_lag, high_lag = int(fps * 60 / BPM_HIGH), int(fps * 60 / BPM_LOW)
    scores = {}
    for lag in range(low_lag, high_lag + 1):
        scores[lag] = sum(head[i] * head[i + lag] for i in range(len(head) - lag))
    lag = max(scores, key=lambda k: scores[k])
    # A parabola through the peak and its neighbours, for a tempo finer than one frame.
    a, b, c = (
        scores.get(lag - 1, scores[lag]),
        scores[lag],
        scores.get(lag + 1, scores[lag]),
    )
    shift = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) else 0.0
    period_frames = lag + max(-1.0, min(1.0, shift))
    bpm = 60 * fps / period_frames
    # The beat grid: the phase at which the onsets pile up when folded on the period.
    phase_frames = max(
        range(int(period_frames)),
        key=lambda p: sum(
            flux[int(p + k * period_frames)]
            for k in range(int((len(flux) - p) / period_frames))
        ),
    )
    phase_s = phase_frames / fps
    bar_s = 4 * 60 / bpm
    bars = []
    t = phase_s
    while t + bar_s <= seconds:
        chunk = samples[int(t * RATE) : int((t + bar_s) * RATE)]
        power = sum(x * x for x in chunk) / max(len(chunk), 1) / 32768**2
        bars.append(10 * math.log10(max(power, 1e-12)))
        t += bar_s
    return TrackInfo(seconds=seconds, bpm=bpm, phase_s=phase_s, bar_db=tuple(bars))


def probe_track_seconds(path: Path) -> float:
    return probe_seconds(path)


def pick_window(
    info: TrackInfo,
    length_s: float,
    free: list[tuple[float, float]],
    *,
    max_spread_db: float,
) -> Window | None:
    """The steadiest window of `length_s` that starts on a beat inside one of the free spans
    (start, end), or None. Steady: the bars inside it change little from one to the next."""
    best: tuple[float, float] | None = None
    beats_per_window = max(1, int(length_s / info.bar_s))
    for span_start, span_end in free:
        first = math.ceil((span_start - info.phase_s) / info.beat_s)
        beat = first
        while True:
            start = info.phase_s + beat * info.beat_s
            if start + length_s > span_end:
                break
            index = round((start - info.phase_s) / info.bar_s)
            bars = info.bar_db[index : index + beats_per_window]
            if len(bars) >= 2:
                mean = sum(bars) / len(bars)
                spread = math.sqrt(sum((b - mean) ** 2 for b in bars) / len(bars))
                if spread <= max_spread_db and (
                    best is None or spread < best[0] - 1e-9
                ):
                    best = (spread, start)
            beat += 4  # on a bar line, so a window starts where the music's phrase does
    return None if best is None else Window(round(best[1], 3), length_s)


def free_spans(
    seconds: float, used: list[tuple[float, float]], *, shortest: float
) -> list[tuple[float, float]]:
    """What is left of [0, seconds] once the used spans are taken out, without pieces shorter
    than `shortest`."""
    spans, cursor = [], 0.0
    for start, end in sorted(used):
        if start - cursor >= shortest:
            spans.append((cursor, start))
        cursor = max(cursor, end)
    if seconds - cursor >= shortest:
        spans.append((cursor, seconds))
    return spans
