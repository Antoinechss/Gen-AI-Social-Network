"""The bank mix (ADR 0057): a real track under a video, the owner's recipe.

- Nobody speaks: the music is the sound, at `open_lufs` from the first frame (no fade in).
- Someone speaks: the music is `duck_below_voice_db` under the voice, low-passed at about 1.4 kHz,
  and lower when the QA needs it (`plan_duck`: measured on the voice's 400 ms windows as the QA
  measures them, never more than `duck_floor_below_voice_db` under the voice, with short dips
  where the voice is soft). It is down in `duck_down_s` (already down when the voice starts) and
  back up in `duck_up_s`, the rise ending on the first cut after the spoken part, where the
  music opens fully.
- A strong bar of the track lands on that cut, and the video starts inside a strong section,
  never in the track's intro. A track without a steady beat lands a swell there instead (its
  "bars" are 0.5 s blocks, its strong section all of it after the intro: music/bank.py).
- Speech is found on the real audio (the plan's timeline only when detection disagrees with it).
- 0.4 s fade out, then the whole mix goes to `final_lufs` under a peak limit. Where the music is
  open between spoken parts, it is levelled on those stretches, after that last gain, as the QA
  measures it (`open_level`).

Two copies of the track make the crossfade: the open one and the low-passed, ducked one; a gain
that follows the speech moves between them. Blocking: run it in a thread.
"""

import statistics
import tempfile
from dataclasses import dataclass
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
from genai_social.music.config import Bank, BankMix, BankQa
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


FRAME_SAMPLES = RATE // 100
"""The music's gains move every 10 ms (ffmpeg's own frames of a WAV file last 100 ms)."""
DIP_RAMP_S = HOP_S
FLOAT = ("-c:a", "pcm_f32le")
"""The working files are float: the open music, raised to its level, must not clip in them."""


@dataclass(frozen=True)
class Duck:
    """How far the music goes down while the voice speaks."""

    gain_db: float
    """The gain of the low-passed copy of the track, against the track as it is."""
    below_voice_db: float
    """How far under the voice's median that puts the music (the recipe asks for 12 dB)."""
    dips: tuple[tuple[float, float, float], ...] = ()
    """(start s, end s, dB more down): short stretches where the voice is soft."""


def plan_duck(
    voice: list[float],
    music: list[float],
    windows: list[int],
    beat: bool,
    mix: BankMix,
    qa: BankQa,
    extra_db: float = 0.0,
) -> Duck:
    """The duck, measured as the QA measures it: `voice` and `music` are the 400 ms levels of the
    voice and of the low-passed track (every 50 ms), `windows` the ones the QA counts.

    The recipe's bed (`duck_below_voice_db` under the voice's median) goes lower until the mean
    and the worst 5% pass with `margin_db` to spare, but never more than
    `duck_floor_below_voice_db` under the voice, so the music stays heard. Where a window is still
    under the worst window's limit (a soft word, a breath), the music dips there, by
    `dip_max_db` at most. `extra_db` (a retry) takes it all that much lower."""
    gaps = sorted(voice[i] - music[i] for i in windows)
    voice_level = statistics.median(voice[i] for i in windows)
    music_level = (
        statistics.median(music[i] for i in windows)
        if beat
        else swell_db([music[i] for i in windows])  # the swells go under the voice
    )
    margin = mix.margin_db
    recipe = voice_level - mix.duck_below_voice_db - music_level
    floor = voice_level - mix.duck_floor_below_voice_db - music_level
    mean = sum(gaps) / len(gaps)
    worst5 = gaps[max(0, int(len(gaps) * 0.05))]
    needed = min(
        mean - (qa.mean_separation_db + margin),
        worst5 - (qa.worst5_separation_db + margin),
    )
    gain = max(floor, min(recipe, needed)) - extra_db

    def dips_to(target: float) -> list[float]:
        down = [0.0] * (max(windows) + 1 + WINDOW_FRAMES)
        for i in windows:
            short = target - (voice[i] - music[i] - gain)
            for f in range(i, i + WINDOW_FRAMES):
                down[f] = max(down[f], min(mix.dip_max_db, short))
        return down

    down = dips_to(qa.worst_separation_db + margin)
    after = sorted(
        voice[i] - music[i] - gain + min(down[i : i + WINDOW_FRAMES]) for i in windows
    )
    if after[max(0, int(len(after) * 0.05))] < qa.worst5_separation_db + margin:
        down = dips_to(qa.worst5_separation_db + margin)  # the floor held the bed up
    return Duck(
        round(gain, 2),
        round(voice_level - music_level - gain, 1),
        _dip_stretches(down),
    )


def _dip_stretches(down: list[float]) -> tuple[tuple[float, float, float], ...]:
    """Frames that dip, as stretches a frame wider on each side, at their deepest dip; stretches
    whose ramps would touch are one."""
    found: list[tuple[float, float, float]] = []
    for a, b in _segments([d > 0.05 for d in down], HOP_S):
        start, end = max(0.0, a - HOP_S), b + HOP_S
        depth = max(down[round(a / HOP_S) : round(b / HOP_S)])
        if found and start - found[-1][1] <= 2 * DIP_RAMP_S:
            found[-1] = (found[-1][0], end, max(found[-1][2], depth))
        else:
            found.append((start, end, depth))
    return tuple((round(a, 3), round(b, 3), round(d, 2)) for a, b, d in found)


def _dip_expression(dips: tuple[tuple[float, float, float], ...]) -> str:
    """The dips as one gain (1 where there is none), as an ffmpeg expression."""
    terms = [
        f"{1 - 10 ** (-d / 20):.4f}*clip((t-{a - DIP_RAMP_S:.3f})/{DIP_RAMP_S}\\,0\\,1)"
        f"*clip(({b + DIP_RAMP_S:.3f}-t)/{DIP_RAMP_S}\\,0\\,1)"
        for a, b, d in dips
    ]
    return f"max(0\\,1-({'+'.join(terms)}))" if terms else "1"


def open_stretches(
    gate: list[tuple[float, float]], duration: float, mix: BankMix
) -> list[tuple[float, float]]:
    """Where nobody speaks (apart from the duck's ramps) for `OPEN_MIN_S` at least: the music is
    open there."""
    return [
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


def open_level(
    levels: list[float], stretches: list[tuple[float, float]], beat: bool
) -> float | None:
    """The music's level where it is open, as the QA measures it: the mean of its 400 ms levels
    there (their swells, for a track without a beat). None: it is never open."""
    found = [
        levels[i]
        for a, b in stretches
        for i in range(int(a / HOP_S), min(len(levels), int((b - 0.4) / HOP_S)))
    ]
    if not found:
        return None
    return sum(found) / len(found) if beat else swell_db(found)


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

        # The music from `offset`, levelled on the track as it plays (its swells, for a track
        # without a beat: not an average the fades pull down).
        raw_music = tmp / "segment.wav"
        run_ffmpeg("-ss", f"{offset:.3f}", "-t", f"{duration:.3f}", "-i", music, "-af", f"apad=whole_dur={duration:.3f}", "-ar", RATE, "-ac", 2, raw_music)  # fmt: skip
        raw_mono = decode_mono(raw_music, RATE)
        level = (
            lufs(raw_music)[0] if track.beat else swell_db(momentary_db(raw_mono, RATE))
        )
        silent = open_stretches(gate, duration, mix)
        # Where it is open between spoken parts, it is levelled there, as the QA measures it.
        open_now = (
            open_level(momentary_db(raw_mono, RATE), silent, track.beat)
            if gate
            else None
        )
        low = tmp / "low.wav"
        run_ffmpeg(
            "-i", raw_music, "-af", f"lowpass=f={mix.duck_lowpass_hz}", *FLOAT, low
        )

        # How far down under the voice, measured on the windows the QA counts.
        duck = Duck(0.0, 0.0)
        if gate:
            windows = _speaking_windows(voice_db, detected or gate, mix.speech_db)
            vm = momentary_db(voice_mono, RATE)
            lm = momentary_db(decode_mono(low, RATE), RATE)
            usable = [i for i in windows if i < min(len(vm), len(lm))]
            if usable:
                duck = plan_duck(vm, lm, usable, track.beat, mix, qa, extra_duck_db)
            else:
                voice_level, music_level = lufs(voice)[0], lufs(low)[0]
                gain_db = voice_level - mix.duck_below_voice_db - extra_duck_db - music_level  # fmt: skip
                duck = Duck(round(gain_db, 2), mix.duck_below_voice_db + extra_duck_db)

        w = _gain_expression(gate, cuts, mix)
        dips = _dip_expression(duck.dips)
        fade = f"afade=t=out:st={max(0.0, duration - mix.fade_out_s):.3f}:d={mix.fade_out_s}"
        opened, processed = tmp / "open.wav", tmp / "processed.wav"

        def music_at(open_db: float) -> None:
            run_ffmpeg(
                "-i", raw_music, "-af", f"volume={open_db:.2f}dB", *FLOAT, opened
            )
            run_ffmpeg(
                "-i", opened, "-i", low,
                "-filter_complex",
                f"[0:a]asetnsamples=n={FRAME_SAMPLES},volume='1-({w})':eval=frame[o];"
                f"[1:a]asetnsamples=n={FRAME_SAMPLES},volume={duck.gain_db:.2f}dB,"
                f"volume='({w})*{dips}':eval=frame[d];"
                f"[o][d]amix=inputs=2:normalize=0,{fade}[m]",
                "-map", "[m]", "-ar", RATE, "-ac", 2, *FLOAT, processed,
            )  # fmt: skip

        open_db = mix.open_lufs - level
        music_at(open_db)
        raw = tmp / "raw.wav"
        run_ffmpeg("-i", voice, "-i", processed, "-filter_complex", "[0:a][1:a]amix=inputs=2:normalize=0,alimiter=limit=0.98:level=false", "-ar", RATE, *FLOAT, raw)  # fmt: skip
        gain = mix.final_lufs - lufs(raw)[0]
        limit = 10 ** (mix.true_peak_db / 20)
        stems = {}
        mixed = tmp / "mixed.wav"
        for _ in range(4):
            if open_now is not None:
                # The last gain moves the open music too: it is asked for after that gain.
                wanted = mix.open_lufs - open_now - gain
                if abs(wanted - open_db) > 0.1:
                    open_db = wanted
                    music_at(open_db)
            # The limiter takes some loudness off peaky music: ask for what it took.
            for name, source in (
                ("voice", voice),
                ("music", processed),
                ("prep", opened),
            ):
                stems[name] = tmp / f"g-{name}.wav"
                run_ffmpeg(
                    "-i", source, "-af", f"volume={gain:.2f}dB", *FLOAT, stems[name]
                )
            run_ffmpeg("-i", stems["voice"], "-i", stems["music"], "-filter_complex", f"[0:a][1:a]amix=inputs=2:normalize=0,alimiter=limit={limit:.3f}:level=false", "-ar", RATE, *FLOAT, mixed)  # fmt: skip
            short = mix.final_lufs - lufs(mixed)[0]
            if abs(short) <= 0.3:
                break
            gain += short
        run_ffmpeg("-i", video, "-i", mixed, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", "-f", "mp4", out)  # fmt: skip

        report = MixReport(
            ok=False, gate=why, speech=[(round(a, 2), round(b, 2)) for a, b in gate],
            silent=[(round(a, 2), round(b, 2)) for a, b in silent],
            music_start_s=offset, cut_s=cut if aligned else None,
            bed_below_voice_db=duck.below_voice_db if gate else None, dips=len(duck.dips),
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
        measured = open_level(
            momentary_db(decode_mono(stems["prep"], RATE), RATE), silent, track.beat
        )
        if measured is not None:
            report.checks["music alone, open (dB)"] = Check(
                round(measured, 1),
                qa.open_lufs[0] <= measured <= qa.open_lufs[1],
                f"{qa.open_lufs[0]} to {qa.open_lufs[1]}",
            )
        if speaks and gate:
            speech_checks(report, stems, detected or gate, gain, qa, mix.speech_db)
        report.ok = all(c.ok for c in report.checks.values())
        return report
