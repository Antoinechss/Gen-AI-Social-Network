"""The mix: music under a video's own audio, locally with ffmpeg, and its QA gate.

The recipe (docs/decisions/0046-music-in-every-video.md):

1. The voice is the video's own audio. Its speech map is where it is above `speech_db`, with short
   gaps merged. The plan's shots that speak are the fallback gate, with each shot ducked a little
   longer (a line can run past its shot).
2. The music window: high-pass, a small pocket where speech lives, and a gain to the bed level.
3. It ducks under speech (a sidechain compressor keyed by a gate tone that is on while speech is),
   swells a little only in silent stretches, and fades in and out.
4. Both are mixed, with one gain to the final loudness and a peak limit.
5. QA, measured on the two stems: the voice must be clearly on top. A mix that fails is never used.

A video with no speech (music only) has no ducking and a higher bed.
"""

import math
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from genai_social.music.audio import (
    AudioError,
    decode_mono,
    frame_db,
    has_audio,
    lufs,
    momentary_db,
    probe_seconds,
    run_ffmpeg,
)
from genai_social.music.config import MusicConfig

RATE = 44100
HOP_S = 0.05
WINDOW_FRAMES = 8
"""A 400 ms window is eight 50 ms frames."""
MIN_ACTIVE = 0.75
"""A window counts as speech when this share of its frames speak: a pause says nothing."""
COVERAGE, STRAY_S = 0.75, 2.0
"""The detected speech must cover this much of the plan's timeline, and not run more than this
many seconds outside it, or the plan's timeline is the gate."""


@dataclass(frozen=True)
class Shot:
    """One shot of the video as planned: where it starts, how long, and whether anyone speaks."""

    start_s: float
    length_s: float
    speaks: bool


@dataclass(frozen=True)
class Check:
    value: float
    ok: bool
    limit: str


@dataclass
class MixReport:
    ok: bool
    gate: str
    attempt: int = 0
    """0 for the recipe as it is; n for the n-th retry (a lower bed, a stronger duck)."""
    checks: dict[str, Check] = field(default_factory=dict)
    speech: list[tuple[float, float]] = field(default_factory=list)
    silent: list[tuple[float, float]] = field(default_factory=list)
    music_start_s: float | None = None
    """Bank mixes: where in the track the video's first frame plays."""
    cut_s: float | None = None
    """Bank mixes: the cut where a strong beat lands (None: no spoken part, or no cut after it)."""
    bed_below_voice_db: float | None = None
    """Bank mixes: how far under the voice's median the music is while it speaks."""
    dips: int = 0
    """Bank mixes: the short stretches where the music dips further, under a soft voice."""

    def failures(self) -> list[str]:
        return [
            f"{name}: {c.value} ({c.limit})"
            for name, c in self.checks.items()
            if not c.ok
        ]


def _segments(mask: list[bool], hop_s: float) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    start: int | None = None
    for index, on in enumerate([*mask, False]):
        if on and start is None:
            start = index
        elif not on and start is not None:
            out.append((start * hop_s, index * hop_s))
            start = None
    return out


def _overlap(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> float:
    return sum(max(0.0, min(x1, y1) - max(x0, y0)) for x0, x1 in a for y0, y1 in b)


def speech_map(
    voice_db: list[float], duration: float, config: MusicConfig
) -> list[tuple[float, float]]:
    """Where the voice speaks: frames above the threshold, short gaps merged, a little early
    and a little late."""
    mix = config.mix
    merged: list[tuple[float, float]] = []
    for a, b in _segments([d > mix.speech_db for d in voice_db], HOP_S):
        if merged and a - merged[-1][1] <= mix.merge_gap_s:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return [(max(0.0, a - mix.pre_s), min(duration, b + mix.post_s)) for a, b in merged]


def timeline_map(
    shots: tuple[Shot, ...], duration: float, config: MusicConfig
) -> list[tuple[float, float]]:
    """The plan's speaking shots as speech: the fallback gate. Each ducks longer than its shot."""
    extra = config.mix.timeline_extra_s
    return [
        (s.start_s + 0.05, min(duration, s.start_s + s.length_s + extra))
        for s in shots
        if s.speaks
    ]


def choose_gate(
    detected: list[tuple[float, float]],
    timeline: list[tuple[float, float]],
    duration: float,
) -> tuple[list[tuple[float, float]], str]:
    """The detected speech map when it agrees with the plan, else the plan's timeline."""
    if not timeline:
        return detected, "detected speech map (the plan has no speaking shot)"
    planned = _overlap(timeline, [(0.0, duration)])
    cover = _overlap(detected, timeline) / max(planned, 1e-9)
    stray = sum(b - a for a, b in detected) - _overlap(detected, timeline)
    if detected and cover >= COVERAGE and stray <= STRAY_S:
        return detected, "detected speech map"
    return (
        timeline,
        f"plan timeline (fallback: detection covered {cover:.0%}, {stray:.1f} s outside)",
    )


def _on_expression(gate: list[tuple[float, float]]) -> str:
    return "+".join(f"between(t\\,{a:.3f}\\,{b:.3f})" for a, b in gate) or "0"


MAX_COMPRESSOR_DUCK_DB = 19.0
"""A sidechain compressor's ratio stops at 20:1, which is a duck of 19 dB (about 16 measured):
a stronger duck than this is made by a second, smooth gain step during the speech."""


def _extra_duck_expression(gate: list[tuple[float, float]], extra_db: float) -> str:
    """The gain, in the speech only, that adds `extra_db` of duck to the compressor's: it comes
    in over 100 ms and goes out over 250 ms (no click)."""
    ramp = "+".join(
        f"clip(min((t-{a:.3f})/0.1\\,({b:.3f}-t)/0.25)\\,0\\,1)" for a, b in gate
    )
    return f"pow(10\\,-{extra_db:.2f}/20*min(1\\,{ramp or '0'}))"


def _swell_expression(silent: list[tuple[float, float]]) -> str:
    return (
        "+".join(
            f"clip(min((t-{a:.3f})/0.35\\,({b:.3f}-t)/0.35)\\,0\\,1)" for a, b in silent
        )
        or "0"
    )


def mix(
    video: Path,
    music: Path,
    out: Path,
    *,
    shots: tuple[Shot, ...],
    speaks: bool,
    config: MusicConfig,
) -> MixReport:
    """Mixes `music` (any length) under `video`'s audio and writes `out` (the video copied, the
    audio replaced). A mix the QA refuses is mixed again, from the same window, with a lower bed
    and a stronger duck (`[mix] retries`; the strongest straight away when the voice is dense).
    Always writes `out` (the last one tried); `report.ok` says whether it may be used. Blocking.
    Raises AudioError if ffmpeg can't do it."""
    report = _mix_once(video, music, out, shots=shots, speaks=speaks, config=config)
    retries = list(enumerate(config.mix.retries, start=1))
    if not report.ok and retries and speaks and _dense(report, video, config):
        retries = retries[-1:]
    for attempt, (bed_db, duck_db, peak_db) in retries:
        if report.ok:
            break
        cfg = config.mix
        stronger = config.model_copy(
            update={
                "mix": cfg.model_copy(
                    update={
                        "bed_lufs": cfg.bed_lufs + bed_db,
                        "duck_db": cfg.duck_db + duck_db,
                        "true_peak_db": cfg.true_peak_db + peak_db,
                    }
                )
            }
        )
        report = _mix_once(
            video, music, out, shots=shots, speaks=speaks, config=stronger
        )
        report.attempt = attempt
    return report


def _dense(report: MixReport, video: Path, config: MusicConfig) -> bool:
    spoken = sum(b - a for a, b in report.speech)
    return spoken / max(probe_seconds(video), 1e-9) >= config.mix.dense_share


def _mix_once(
    video: Path,
    music: Path,
    out: Path,
    *,
    shots: tuple[Shot, ...],
    speaks: bool,
    config: MusicConfig,
) -> MixReport:
    cfg, qa = config.mix, config.qa
    duration = probe_seconds(video)
    with tempfile.TemporaryDirectory(prefix="music-mix-") as folder:
        tmp = Path(folder)
        voice = tmp / "voice.wav"
        if has_audio(video):
            run_ffmpeg("-i", video, "-vn", "-ac", 2, "-ar", RATE, voice)
        else:
            run_ffmpeg(
                "-f",
                "lavfi",
                "-i",
                f"anullsrc=r={RATE}:cl=stereo",
                "-t",
                f"{duration:.3f}",
                voice,
            )

        detected = (
            speech_map(
                frame_db(decode_mono(voice, 16000), 16000, HOP_S), duration, config
            )
            if speaks
            else []
        )
        gate, why = (
            choose_gate(detected, timeline_map(shots, duration, config), duration)
            if speaks
            else ([], "no speech")
        )
        silent = [
            (a, b)
            for a, b in _segments(
                [
                    not any(s <= t * HOP_S < e for s, e in gate)
                    for t in range(int(duration / HOP_S))
                ],
                HOP_S,
            )
            if b - a >= cfg.silent_min_s
        ]

        bed = cfg.bed_lufs if speaks else cfg.music_only_bed_lufs
        pre = tmp / "prep0.wav"
        run_ffmpeg(
            "-i", music, "-t", f"{duration:.3f}",
            "-af", f"highpass=f={cfg.highpass_hz},equalizer=f={cfg.pocket_hz}:t=q:w=0.8:g={cfg.pocket_db},apad=whole_dur={duration:.3f}",
            "-ar", RATE, "-ac", 2, pre,
        )  # fmt: skip
        prep = tmp / "prep.wav"
        run_ffmpeg("-i", pre, "-af", f"volume={bed - lufs(pre)[0]:.2f}dB", prep)
        bed_measured = lufs(prep)[0]

        swell = f"1+{10 ** ((cfg.swell_db if speaks else 0.0) / 20) - 1:.3f}*({_swell_expression(silent)})"
        fades = f"afade=t=in:st=0:d={cfg.fade_in_s},afade=t=out:st={max(0.0, duration - cfg.fade_out_s):.3f}:d={cfg.fade_out_s}"
        if speaks:
            compressed = min(cfg.duck_db, MAX_COMPRESSOR_DUCK_DB)
            extra = cfg.duck_db - compressed
            ratio = 1 / (
                1 - compressed / 20.0
            )  # a -10 dBFS key against a -30 dB threshold
            more = (
                f"volume='{_extra_duck_expression(gate, extra)}':eval=frame,"
                if extra > 0
                else ""
            )
            graph = (
                f"sine=f=1000:sample_rate={RATE}:d={duration:.3f},volume=2.528,aformat=channel_layouts=stereo,"
                f"volume=0:enable='not({_on_expression(gate)})'[key];"
                f"[0:a][key]sidechaincompress=threshold=0.0316:ratio={ratio:.3f}:attack=15:release=500:makeup=1:knee=1:detection=peak[duck];"
                f"[duck]{more}volume='{swell}':eval=frame,{fades}[m]"
            )
        else:
            graph = f"[0:a]volume='{swell}':eval=frame,{fades}[m]"
        processed = tmp / "processed.wav"
        run_ffmpeg(
            "-i",
            prep,
            "-filter_complex",
            graph,
            "-map",
            "[m]",
            "-ar",
            RATE,
            "-ac",
            2,
            processed,
        )

        raw = tmp / "raw.wav"
        run_ffmpeg(
            "-i",
            voice,
            "-i",
            processed,
            "-filter_complex",
            "[0:a][1:a]amix=inputs=2:normalize=0,alimiter=limit=0.98:level=false",
            "-ar",
            RATE,
            raw,
        )
        gain = cfg.final_lufs - lufs(raw)[0]
        limit = 10 ** (cfg.true_peak_db / 20)
        stems = {}
        for name, source in (("voice", voice), ("music", processed), ("prep", prep)):
            stems[name] = tmp / f"g-{name}.wav"
            run_ffmpeg("-i", source, "-af", f"volume={gain:.2f}dB", stems[name])
        mixed = tmp / "mixed.wav"
        run_ffmpeg(
            "-i",
            stems["voice"],
            "-i",
            stems["music"],
            "-filter_complex",
            f"[0:a][1:a]amix=inputs=2:normalize=0,alimiter=limit={limit:.3f}:level=false",
            "-ar",
            RATE,
            mixed,
        )
        run_ffmpeg("-i", video, "-i", mixed, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", "-f", "mp4", out)  # fmt: skip

        report = MixReport(ok=False, gate=why, speech=[(round(a, 2), round(b, 2)) for a, b in gate],
                           silent=[(round(a, 2), round(b, 2)) for a, b in silent])  # fmt: skip
        final_lufs, final_peak = lufs(out)
        report.checks["bed (music alone, LUFS)"] = Check(
            round(bed_measured, 1),
            abs(bed_measured - bed) <= 1.5,
            f"{bed - 1.5} to {bed + 1.5}",
        )
        report.checks["final loudness (LUFS)"] = Check(
            round(final_lufs, 1),
            qa.final_lufs[0] <= final_lufs <= qa.final_lufs[1],
            f"{qa.final_lufs[0]} to {qa.final_lufs[1]}",
        )
        report.checks["final true peak (dBFS)"] = Check(
            round(final_peak, 1),
            final_peak <= qa.true_peak_max_db,
            f"<= {qa.true_peak_max_db}",
        )
        if speaks:
            speech_checks(
                report, stems, detected, gain, config.qa, config.mix.speech_db
            )
        report.ok = all(c.ok for c in report.checks.values())
        return report


class SpeechQa(Protocol):
    """The limits both mixes (the generated pool's and the bank's) are checked against."""

    mean_separation_db: float
    worst5_separation_db: float
    worst_separation_db: float
    duck_depth_db: float
    min_speaking_windows: int


def speech_checks(
    report: MixReport,
    stems: dict[str, Path],
    detected: list[tuple[float, float]],
    gain: float,
    qa: SpeechQa,
    speech_db: float,
) -> None:
    """The voice against the music over the 400 ms windows where she speaks."""
    voice, music, prep = (
        decode_mono(stems[k], RATE) for k in ("voice", "music", "prep")
    )
    vdb, mdb, pdb = (
        frame_db(voice, RATE, HOP_S),
        frame_db(music, RATE, HOP_S),
        frame_db(prep, RATE, HOP_S),
    )
    n = min(len(vdb), len(mdb), len(pdb))
    threshold = speech_db + gain
    speech = [
        i
        for i in range(n)
        if vdb[i] > threshold and any(s <= i * HOP_S < e for s, e in detected)
    ]
    duck = [pdb[i] - mdb[i] for i in speech]
    vm, mm = momentary_db(voice, RATE), momentary_db(music, RATE)
    k = min(len(vm), len(mm))
    speaking = []
    for i in range(k):
        inside = any(s <= i * HOP_S and i * HOP_S + 0.4 <= e for s, e in detected)
        active = (
            sum(1 for d in vdb[i : i + WINDOW_FRAMES] if d > threshold) / WINDOW_FRAMES
        )
        if inside and active >= MIN_ACTIVE:
            speaking.append(vm[i] - mm[i])
    if len(speaking) < qa.min_speaking_windows or not duck:
        report.checks["speaking windows"] = Check(
            len(speaking), False, f">= {qa.min_speaking_windows}"
        )
        return
    speaking.sort()
    mean = sum(speaking) / len(speaking)
    p5 = speaking[max(0, int(len(speaking) * 0.05))]
    depth = sum(duck) / len(duck)
    report.checks["voice minus music, mean (dB)"] = Check(
        round(mean, 1), mean >= qa.mean_separation_db, f">= {qa.mean_separation_db}"
    )
    report.checks["voice minus music, worst 5% (dB)"] = Check(
        round(p5, 1), p5 >= qa.worst5_separation_db, f">= {qa.worst5_separation_db}"
    )
    report.checks["voice minus music, worst window (dB)"] = Check(
        round(speaking[0], 1),
        speaking[0] >= qa.worst_separation_db,
        f">= {qa.worst_separation_db}",
    )
    report.checks["duck depth in speech (dB)"] = Check(
        round(depth, 1), depth >= qa.duck_depth_db, f">= {qa.duck_depth_db}"
    )
    if math.isnan(depth):
        report.checks["duck depth in speech (dB)"] = Check(0.0, False, "not measurable")


__all__ = ["AudioError", "Check", "MixReport", "Shot", "mix", "speech_checks"]
