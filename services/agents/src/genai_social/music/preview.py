"""A free, local preview of the bank mix on a video that exists (ADR 0057): listen to it before
anything is imported or published. Reads the video and one track from disk, writes a new file,
changes nothing else: no database, no storage, no paid call.

`python -m genai_social.music preview VIDEO --track FILE.mp3 [--out OUT.mp4]`
`python -m genai_social.music preview VIDEO --folder MUSIC_DIR --mood party`
"""

import re
import subprocess
from collections.abc import Callable
from pathlib import Path

from genai_social.music import bank, bankmix
from genai_social.music.audio import decode_mono, frame_db, has_audio, probe_seconds
from genai_social.music.config import Bank
from genai_social.music.mixer import HOP_S, RATE, MixReport

SCENE = 0.3
"""How different two frames must be to count as a cut."""


def scene_cuts(video: Path, threshold: float = SCENE) -> tuple[float, ...]:
    """Where the picture cuts, by comparing frames (the video's shot list isn't known here)."""
    done = subprocess.run(
        ["ffmpeg", "-nostats", "-i", str(video), "-vf", f"select='gt(scene,{threshold})',showinfo", "-an", "-f", "null", "-"],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    times = [float(m) for m in re.findall(r"pts_time:([\d.]+)", done.stderr)]
    return tuple(t for t in times if t > 0.2)


def find_track(folder: Path, mood: str, config: Bank) -> Path:
    """The first readable MP3 in the mood's folder."""
    folders, _ = bank.mood_folders(folder, config)
    mine = [f for f, m in folders.items() if m == mood]
    if not mine:
        raise bank.Refused(f"no folder for the mood {mood!r} in {folder}")
    for path in sorted(p for p in mine[0].rglob("*.mp3") if not p.name.startswith(".")):
        try:
            bank.analyse_file(path, config, mood)
        except bank.Refused:
            continue
        return path
    raise bank.Refused(f"no usable MP3 in {mine[0]}")


def preview(
    video: Path,
    track: Path,
    out: Path,
    config: Bank,
    say: Callable[[str], None] = print,
) -> MixReport:
    """Mixes `track` under `video` into `out`, and says what it did and what the QA found."""
    found = bank.analyse_file(track, config, bank.mood_of(track, config))
    seconds = probe_seconds(video)
    cuts = scene_cuts(video)
    speech = (
        bankmix.speech_gate(
            frame_db(decode_mono(video, RATE), RATE, HOP_S), seconds, config.mix
        )
        if has_audio(video)
        else []
    )
    say(
        f"video: {seconds:.1f} s, cuts at {', '.join(f'{c:.1f}' for c in cuts) or 'none found'}"
    )
    say(f"speech: {', '.join(f'{a:.1f}-{b:.1f} s' for a, b in speech) or 'none heard'}")
    say(f"track: {track.name}, {found.tempo}, {found.lufs:.1f} LUFS")
    report = bankmix.mix_bank(
        video, track, out, track=found, cuts=cuts, timeline=[], speaks=bool(speech), config=config
    )  # fmt: skip
    say(
        f"music starts at {report.music_start_s:.1f} s of the track"
        + (
            f", a {'strong bar' if found.beat else 'swell'} on the cut at {report.cut_s:.1f} s"
            if report.cut_s is not None
            else ", no cut to land on"
        )
    )
    for name, check in report.checks.items():
        say(f"  {'ok  ' if check.ok else 'FAIL'} {name}: {check.value} ({check.limit})")
    say(f"{'passes the QA' if report.ok else 'REFUSED by the QA'}: {out}")
    return report
