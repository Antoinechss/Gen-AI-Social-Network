"""The bank mix (ADR 0057): a real track under a video, the owner's recipe.

- Nobody speaks: the music is the sound, at `open_lufs` from the first frame (no fade in).
- Someone speaks: the music is `duck_below_voice_db` under the voice, low-passed at about 1.4 kHz.
  It is down in `duck_down_s` (already down when the voice starts) and back up in `duck_up_s`,
  the rise ending on the first cut after the spoken part, where the music opens fully.
- A strong bar of the track lands on that cut, and the video starts inside a strong section,
  never in the track's intro. A track without a steady beat lands a swell there instead (its
  "bars" are 0.5 s blocks, its strong section all of it after the intro: music/bank.py).
- Speech is found on the real audio (the plan's timeline only when detection disagrees with it).
- 0.4 s fade out, then the whole mix goes to `final_lufs` under a peak limit.

Two copies of the track make the crossfade: the open one and the low-passed, ducked one; a gain
that follows the speech moves between them. Blocking: run it in a thread.
"""

import statistics
import tempfile
from pathlib import Path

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
from genai_social.music.bank import Analysis
from genai_social.music.config import Bank, BankMix
from genai_social.music.mixer import (
    HOP_S,
    MIN_ACTIVE,
    RATE,
    WINDOW_FRAMES,
    Check,
    MixReport,
    _segments,
    choose_gate,
    speech_checks,
)

OPEN_MIN_S = 0.8
"""A stretch with no speech this long (apart from the ramps) is where the open level is checked."""
SWELL_PERCENTILE = 0.9
"""A track without a steady beat swings between swells and fades: its level is the level of its
swells, this high in its momentary levels, not its average (which the fades pull down)."""


def swell_db(levels: list[float]) -> float:
    """The level of a beatless track's swells: a high percentile of its momentary levels."""
    ordered = sorted(levels)
    return ordered[min(len(ordered) - 1, int(len(ordered) * SWELL_PERCENTILE))]


def speech_gate(
    voice_db: list[float], duration: float, mix: BankMix
) -> list[tuple[float, float]]:
    """Where the voice speaks: frames above the threshold, short gaps merged, a little early
    and a little late."""
    merged: list[tuple[float, float]] = []
    for a, b in _segments([d > mix.speech_db for d in voice_db], HOP_S):
        if merged and a - merged[-1][1] <= mix.merge_gap_s:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return [(max(0.0, a - mix.pre_s), min(duration, b + mix.post_s)) for a, b in merged]


def first_cut_after(
    cuts: tuple[float, ...], moment: float, slack_s: float = 0.05
) -> float | None:
    return next((c for c in sorted(cuts) if c >= moment - slack_s), None)


def pick_offset(
    track: Analysis,
    duration: float,
    cut: float | None,
    config: Bank,
) -> tuple[float, bool]:
    """Where in the track the video's first frame plays, and whether a strong bar (a swell, for a
    track without a beat) lands on `cut`.

    A strong bar (the best starts first, then every bar of the strong sections, strongest first)
    on the cut, and the first frame inside a strong section; else the best start itself at the
    first frame. Raises AudioError when the track has no room for the video."""
    room = track.seconds - config.mix.end_margin_s - duration
    bar_s = track.bar_s
    lines = []
    for start, end in track.strong:
        first = round((start - track.phase_s) / bar_s)
        for k in range(max(0, int((end - start) / bar_s))):
            index = first + k
            if 0 <= index < len(track.bar_db):
                lines.append((track.bar_db[index], track.phase_s + index * bar_s))
    ranked = list(track.starts) + [t for _, t in sorted(lines, reverse=True)]

    def inside(t: float) -> bool:
        return any(a - 1e-6 <= t < b for a, b in track.strong)

    if cut is not None:
        for bar in ranked:
            offset = bar - cut
            if 0 <= offset <= room and inside(offset):
                return round(offset, 3), True
    for bar in ranked:
        if 0 <= bar <= room:
            return round(bar, 3), False
    raise AudioError(
        f"the track has no strong start with {duration:.0f} s of room after it"
    )


def _gain_expression(
    speech: list[tuple[float, float]], cuts: tuple[float, ...], mix: BankMix
) -> str:
    """W(t), 0 where the music is open and 1 where it is ducked, as an ffmpeg expression."""
    terms = []
    for a, b in speech:
        cut = first_cut_after(cuts, b - mix.post_s, 0.3)
        rise = (
            max(b, cut - mix.duck_up_s)
            if cut is not None and cut - b <= mix.cut_snap_s
            else b
        )
        terms.append(
            f"clip((t-{a - mix.duck_down_s:.3f})/{mix.duck_down_s}\\,0\\,1)"
            f"*clip(({rise + mix.duck_up_s:.3f}-t)/{mix.duck_up_s}\\,0\\,1)"
        )
    return f"min(1\\,{'+'.join(terms)})" if terms else "0"


def _speaking_windows(
    voice_db: list[float], gate: list[tuple[float, float]], threshold: float
) -> list[int]:
    """Indexes of the 400 ms windows (every 50 ms) that are inside the speech and mostly voiced."""
    found = []
    for i in range(len(voice_db) - WINDOW_FRAMES + 1):
        inside = any(s <= i * HOP_S and i * HOP_S + 0.4 <= e for s, e in gate)
        active = sum(1 for d in voice_db[i : i + WINDOW_FRAMES] if d > threshold)
        if inside and active / WINDOW_FRAMES >= MIN_ACTIVE:
            found.append(i)
    return found


def mix_bank(
    video: Path,
    music: Path,
    out: Path,
    *,
    track: Analysis,
    cuts: tuple[float, ...],
    timeline: list[tuple[float, float]],
    speaks: bool,
    config: Bank,
    extra_duck_db: float = 0.0,
) -> MixReport:
    """Writes `out` (the video copied, its audio replaced) and says whether the QA passes it.
    `cuts` are the shot boundaries (seconds into the video); `timeline` the plan's speaking
    shots, used only when detecting speech disagrees with them. Raises AudioError."""
    mix, qa = config.mix, config.qa
    duration = probe_seconds(video)
    with tempfile.TemporaryDirectory(prefix="bank-mix-") as folder:
        tmp = Path(folder)
        voice = tmp / "voice.wav"
        if has_audio(video):
            run_ffmpeg("-i", video, "-vn", "-ac", 2, "-ar", RATE, voice)
        else:
            run_ffmpeg("-f", "lavfi", "-i", f"anullsrc=r={RATE}:cl=stereo", "-t", f"{duration:.3f}", voice)  # fmt: skip
        voice_mono = decode_mono(voice, RATE)
        voice_db = frame_db(voice_mono, RATE, HOP_S)
        detected = speech_gate(voice_db, duration, mix) if speaks else []
        gate, why = (
            choose_gate(detected, timeline, duration) if speaks else ([], "no speech")
        )

        # A line may end a little before or after its shot does: the cut is the first one after
        # the speech actually stopped (the gate's end less its tail), give or take 0.3 s.
        cut = first_cut_after(cuts, gate[0][1] - mix.post_s, 0.3) if gate else None
        offset, aligned = pick_offset(track, duration, cut, config)

        # The music from `offset`, at the open level.
        raw_music = tmp / "segment.wav"
        run_ffmpeg("-ss", f"{offset:.3f}", "-t", f"{duration:.3f}", "-i", music, "-af", f"apad=whole_dur={duration:.3f}", "-ar", RATE, "-ac", 2, raw_music)  # fmt: skip
        opened = tmp / "open.wav"
        # A beatless track is levelled on its swells, not on an average the fades pull down.
        level = (
            lufs(raw_music)[0]
            if track.beat
            else swell_db(momentary_db(decode_mono(raw_music, RATE), RATE))
        )
        run_ffmpeg("-i", raw_music, "-af", f"volume={mix.open_lufs - level:.2f}dB", opened)  # fmt: skip
        low = tmp / "low.wav"
        run_ffmpeg("-i", opened, "-af", f"lowpass=f={mix.duck_lowpass_hz}", low)

        # How far down: `duck_below_voice_db` under the voice, measured as the QA measures it.
        duck_gain = 0.0
        if gate:
            threshold = mix.speech_db
            windows = _speaking_windows(voice_db, gate, threshold)
            vm = momentary_db(voice_mono, RATE)
            lm = momentary_db(decode_mono(low, RATE), RATE)
            usable = [i for i in windows if i < min(len(vm), len(lm))]
            if usable:
                voice_level = statistics.median(vm[i] for i in usable)
                music_level = (
                    statistics.median(lm[i] for i in usable)
                    if track.beat
                    else swell_db(
                        [lm[i] for i in usable]
                    )  # duck the swells under the voice
                )
            else:
                voice_level, music_level = lufs(voice)[0], lufs(low)[0]
            duck_gain = (voice_level - (mix.duck_below_voice_db + extra_duck_db)) - music_level  # fmt: skip

        w = _gain_expression(gate, cuts, mix)
        fade = f"afade=t=out:st={max(0.0, duration - mix.fade_out_s):.3f}:d={mix.fade_out_s}"
        processed = tmp / "processed.wav"
        run_ffmpeg(
            "-i", opened, "-i", low,
            "-filter_complex",
            f"[0:a]volume='1-({w})':eval=frame[o];"
            f"[1:a]volume={duck_gain:.2f}dB,volume='{w}':eval=frame[d];"
            f"[o][d]amix=inputs=2:normalize=0,{fade}[m]",
            "-map", "[m]", "-ar", RATE, "-ac", 2, processed,
        )  # fmt: skip

        raw = tmp / "raw.wav"
        run_ffmpeg("-i", voice, "-i", processed, "-filter_complex", "[0:a][1:a]amix=inputs=2:normalize=0,alimiter=limit=0.98:level=false", "-ar", RATE, raw)  # fmt: skip
        gain = mix.final_lufs - lufs(raw)[0]
        limit = 10 ** (mix.true_peak_db / 20)
        stems = {}
        mixed = tmp / "mixed.wav"
        for _ in range(3):
            # The limiter takes some loudness off peaky music: ask for what it took, twice at most.
            for name, source in (
                ("voice", voice),
                ("music", processed),
                ("prep", opened),
            ):
                stems[name] = tmp / f"g-{name}.wav"
                run_ffmpeg("-i", source, "-af", f"volume={gain:.2f}dB", stems[name])
            run_ffmpeg("-i", stems["voice"], "-i", stems["music"], "-filter_complex", f"[0:a][1:a]amix=inputs=2:normalize=0,alimiter=limit={limit:.3f}:level=false", "-ar", RATE, mixed)  # fmt: skip
            short = mix.final_lufs - lufs(mixed)[0]
            if abs(short) <= 0.3:
                break
            gain += short
        run_ffmpeg("-i", video, "-i", mixed, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", "-f", "mp4", out)  # fmt: skip

        silent = [
            (a, b)
            for a, b in _segments(
                [
                    not any(s - mix.duck_down_s <= t * HOP_S < e + mix.duck_up_s for s, e in gate)
                    for t in range(int(duration / HOP_S))
                ],
                HOP_S,
            )
            if b - a >= OPEN_MIN_S
        ]  # fmt: skip
        report = MixReport(
            ok=False, gate=why, speech=[(round(a, 2), round(b, 2)) for a, b in gate],
            silent=[(round(a, 2), round(b, 2)) for a, b in silent],
            music_start_s=offset, cut_s=cut if aligned else None,
        )  # fmt: skip
        final_lufs, final_peak = lufs(out)
        report.checks["final loudness (LUFS)"] = Check(
            round(final_lufs, 1),
            qa.final_lufs[0] <= final_lufs <= qa.final_lufs[1],
            f"{qa.final_lufs[0]} to {qa.final_lufs[1]}",
        )
        report.checks["final true peak (dBFS)"] = Check(
            round(final_peak, 1), final_peak <= qa.true_peak_max_db, f"<= {qa.true_peak_max_db}"
        )  # fmt: skip
        open_db = momentary_db(decode_mono(stems["prep"], RATE), RATE)
        levels = [
            open_db[i]
            for a, b in silent
            for i in range(int(a / HOP_S), min(len(open_db), int((b - 0.4) / HOP_S)))
        ]
        if levels:
            level = sum(levels) / len(levels) if track.beat else swell_db(levels)
            report.checks["music alone, open (dB)"] = Check(
                round(level, 1),
                qa.open_lufs[0] <= level <= qa.open_lufs[1],
                f"{qa.open_lufs[0]} to {qa.open_lufs[1]}",
            )
        if speaks and gate:
            speech_checks(report, stems, detected or gate, gain, qa, mix.speech_db)
        report.ok = all(c.ok for c in report.checks.values())
        return report
