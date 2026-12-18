"""The music bank (ADR 0057): real tracks the owner picked by hand, one folder per mood.

This module is the free, local part: reading what is in a file (tempo, beats, loudness, strong
sections, best starts), refusing a broken one with its reason, and reading a folder of moods. The
files go to private storage and their analysis to `agent.music_bank` (db/music_bank.py); nothing
here reaches the network or a paid call, and a file is never served on its own.
"""

import hashlib
import math
import re
import statistics
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import UUID

from genai_social.media.storage import extension_of
from genai_social.music import windows
from genai_social.music.audio import AudioError, decode_mono, lufs
from genai_social.music.config import Bank

FOLDER = re.compile(r"^\s*\d+\s*[-_. ]?\s*(?P<mood>[A-Za-z]+)\s*$")
"""A mood folder: "1 party", "2 sunny", ... (the number only orders them)."""

BLOCK_S = 0.5
"""A track without a steady beat has its level read in blocks of this length instead of bars.
Fixed in code: the levels stored for such a track are counted in it."""
SWELL_BEFORE = 4
"""A swell is compared with this many blocks before it (2 s), and two swells are this far apart."""


class Refused(Exception):
    """A file that can't be used, with the reason to show the owner."""


@dataclass(frozen=True)
class Analysis:
    seconds: float
    bpm: float
    phase_s: float
    """0 for a track without a steady beat (`beat` is False)."""
    lufs: float
    true_peak_db: float
    bar_db: tuple[float, ...]
    """The level of each bar, or of each 0.5 s block for a track without a beat (dBFS)."""
    strong: tuple[tuple[float, float], ...]
    """Strong sections after the intro, as (start_s, end_s). Without a beat: all of the track
    after its intro."""
    starts: tuple[float, ...]
    """Best starts first: a strong bar after quieter ones, then the strong sections' own starts.
    Without a beat: the swells, biggest rise first."""

    @property
    def beat(self) -> bool:
        return self.bpm > 0

    @property
    def bar_s(self) -> float:
        return 240.0 / self.bpm if self.beat else BLOCK_S

    @property
    def tempo(self) -> str:
        return f"{self.bpm:.0f} BPM" if self.beat else "no steady beat"


@dataclass(frozen=True)
class BankTrack:
    id: UUID
    mood: str
    source_name: str
    sha256: str
    media_uri: str
    analysis: Analysis
    created_at: datetime
    energy: str | None = None
    """calm, medium or high: measured at import, or the owner's override. None for a track
    imported before energy existed: `energy_of` measures it then."""


def strong_db(analysis: Analysis) -> float:
    """The mean level of the bars inside the strong sections (dBFS), the track's own level when
    it plays at full strength."""
    bars = [
        level
        for index, level in enumerate(analysis.bar_db)
        if any(
            start - 1e-3 <= analysis.phase_s + index * analysis.bar_s < end - 1e-3
            for start, end in analysis.strong
        )
    ]
    return statistics.fmean(bars) if bars else statistics.fmean(analysis.bar_db)


def measured_energy(analysis: Analysis, config: Bank) -> str:
    """calm, medium or high, from the tempo and the strong sections' level ([bank.energy]). A track
    without a beat has no tempo point."""
    return config.energy.of(
        analysis.bpm if analysis.beat else None, strong_db(analysis)
    )


def energy_of(track: BankTrack, config: Bank) -> str:
    """The track's energy: the stored one (measured at import or overridden), else measured."""
    return track.energy or measured_energy(track.analysis, config)


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def strong_sections(
    bar_db: tuple[float, ...], phase_s: float, bar_s: float, config: Bank
) -> tuple[tuple[float, float], ...]:
    """Runs of bars at the track's usual level or above, never in its first bars (its intro)."""
    if len(bar_db) <= config.intro_bars:
        return ()
    level = statistics.median(bar_db[config.intro_bars :]) + config.strong_margin_db
    sections, first = [], None
    for index in range(config.intro_bars, len(bar_db) + 1):
        strong = index < len(bar_db) and bar_db[index] >= level
        if strong and first is None:
            first = index
        elif not strong and first is not None:
            if index - first >= config.strong_min_bars:
                sections.append((phase_s + first * bar_s, phase_s + index * bar_s))
            first = None
    return tuple((round(a, 3), round(b, 3)) for a, b in sections)


def best_starts(
    bar_db: tuple[float, ...],
    phase_s: float,
    bar_s: float,
    seconds: float,
    sections: tuple[tuple[float, float], ...],
    config: Bank,
) -> tuple[float, ...]:
    """Bars where the music lifts: a strong bar at least `jump_db` above the two bars before it
    (strongest jump first). The strong sections' own starts come after them, so that there is
    always one."""
    jumps = []
    for start, end in sections:
        first = round((start - phase_s) / bar_s)
        last = round((end - phase_s) / bar_s)
        for index in range(max(first, 2), last):
            before = (bar_db[index - 1] + bar_db[index - 2]) / 2
            if (jump := bar_db[index] - before) >= config.jump_db:
                jumps.append((jump, phase_s + index * bar_s))
    ordered = [t for _, t in sorted(jumps, reverse=True)]
    ordered += [start for start, _ in sections]
    seen: list[float] = []
    for t in ordered:
        if t + config.room_s <= seconds and all(abs(t - s) > 1e-3 for s in seen):
            seen.append(round(t, 3))
    return tuple(seen[: config.max_starts])


def block_levels(path: Path) -> tuple[float, ...]:
    """The level of each 0.5 s block of the file (dBFS), for a track without a beat."""
    samples = decode_mono(path, windows.RATE)
    size = int(BLOCK_S * windows.RATE)
    levels = []
    for start in range(0, len(samples) - size + 1, size):
        power = sum(x * x for x in samples[start : start + size]) / size / 32768**2
        levels.append(round(10 * math.log10(max(power, 1e-12)), 2))
    return tuple(levels)


def swells(
    levels: tuple[float, ...], seconds: float, config: Bank
) -> tuple[float, ...]:
    """Where a track without a beat lifts: a block at least `swell_db` louder than the mean of the
    2 s before it, after the intro, with `room_s` of track after it. The biggest rise first; of
    two swells closer than 2 s, only the bigger one."""
    first = max(SWELL_BEFORE, math.ceil(config.no_beat.intro_s / BLOCK_S - 1e-9))
    rises = []
    for index in range(first, len(levels)):
        rise = levels[index] - statistics.fmean(levels[index - SWELL_BEFORE : index])
        if (
            rise >= config.no_beat.swell_db
            and index * BLOCK_S + config.room_s <= seconds
        ):
            rises.append((rise, index))
    kept: list[int] = []
    for _, index in sorted(rises, key=lambda r: (-r[0], r[1])):
        if all(abs(index - other) >= SWELL_BEFORE for other in kept):
            kept.append(index)
    return tuple(round(i * BLOCK_S, 3) for i in kept[: config.max_starts])


def _without_beat(
    path: Path, seconds: float, loudness: float, peak: float, config: Bank
) -> Analysis:
    levels = block_levels(path)
    starts = swells(levels, seconds, config)
    if not starts:
        raise Refused(
            f"no steady beat, and no swell (a rise of {config.no_beat.swell_db:.0f} dB after its "
            f"first {config.no_beat.intro_s:.0f} s) with {config.room_s:.0f} s of track after it"
        )
    return Analysis(
        seconds=round(seconds, 2), bpm=0.0, phase_s=0.0, lufs=round(loudness, 2),
        true_peak_db=round(peak, 2), bar_db=levels,
        strong=((config.no_beat.intro_s, round(seconds, 3)),), starts=starts,
    )  # fmt: skip


def mood_of(path: Path, config: Bank) -> str | None:
    """The mood of the folder a file is in (a mood folder above it), if any."""
    for folder in path.parents:
        match = FOLDER.match(folder.name)
        if match and (mood := match.group("mood").lower()) in config.moods:
            return mood
    return None


def analyse_file(path: Path, config: Bank, mood: str | None = None) -> Analysis:
    """Everything the choice and the mix need. Raises Refused, with the reason. A track with no
    strong section on a beat is taken only in the moods of [bank.no_beat], read by its swells."""
    if extension_of(path) != "mp3":
        raise Refused(
            "it isn't an MP3 (or it is broken: its content doesn't read as one)"
        )
    try:
        info = windows.analyse(path)
        loudness, peak = lufs(path)
    except AudioError as exc:
        raise Refused(f"it can't be read: {exc}") from None
    if info.seconds < config.min_seconds:
        raise Refused(
            f"it is {info.seconds:.0f} s long, under the {config.min_seconds:.0f} s minimum"
        )
    if info.seconds > config.max_seconds:
        raise Refused(
            f"it is {info.seconds:.0f} s long, over the {config.max_seconds:.0f} s maximum"
        )
    if loudness < config.silent_lufs:
        raise Refused(f"it is silent or nearly ({loudness:.0f} LUFS)")
    if len(info.bar_db) < config.intro_bars + config.strong_min_bars:
        raise Refused("it has too few bars to find a beat in")
    sections = strong_sections(info.bar_db, info.phase_s, info.bar_s, config)
    if not sections:
        if mood in config.no_beat.moods:
            return _without_beat(path, info.seconds, loudness, peak, config)
        raise Refused(
            "no strong section after its intro (no steady beat found); only "
            f"{' and '.join(config.no_beat.moods)} take a track without a beat"
        )
    starts = best_starts(
        info.bar_db, info.phase_s, info.bar_s, info.seconds, sections, config
    )
    if not starts:
        raise Refused(f"no start leaves {config.room_s:.0f} s of track after it")
    return Analysis(
        seconds=round(info.seconds, 2), bpm=round(info.bpm, 2), phase_s=round(info.phase_s, 3),
        lufs=round(loudness, 2), true_peak_db=round(peak, 2),
        bar_db=tuple(round(b, 2) for b in info.bar_db), strong=sections, starts=starts,
    )  # fmt: skip


@dataclass(frozen=True)
class Candidate:
    """A file found in a mood folder, and what importing it would do."""

    path: Path
    mood: str
    sha256: str
    state: str
    """`new`, `known` (already in the bank) or `refused`."""
    reason: str = ""
    analysis: Analysis | None = None
    energy: str = ""
    """What importing it would store: measured, or the owner's override."""
    measured: str = ""
    """What was measured (empty for a known file, which isn't read again)."""


def mood_folders(root: Path, config: Bank) -> tuple[dict[Path, str], list[str]]:
    """The folders of moods in `root`, and what is wrong with the others."""
    found, problems = {}, []
    for folder in sorted(
        p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")
    ):
        match = FOLDER.match(folder.name)
        mood = match.group("mood").lower() if match else ""
        if mood in config.moods:
            found[folder] = mood
        else:
            problems.append(
                f"folder {folder.name!r} is not a mood ({', '.join(config.moods)}): skipped"
            )
    return found, problems


def scan(
    root: Path, config: Bank, known: set[str]
) -> tuple[list[Candidate], list[str]]:
    """Every file of the mood folders, read and judged; nothing is changed."""
    folders, problems = mood_folders(root, config)
    out = []
    for folder, mood in folders.items():
        for path in sorted(
            p for p in folder.rglob("*") if p.is_file() and not p.name.startswith(".")
        ):
            digest = sha256_of(path)
            if digest in known:
                out.append(Candidate(path, mood, digest, "known"))
                continue
            try:
                analysis = analyse_file(path, config, mood)
                energy = measured_energy(analysis, config)
                out.append(
                    Candidate(
                        path,
                        mood,
                        digest,
                        "new",
                        analysis=analysis,
                        energy=energy,
                        measured=energy,
                    )
                )
            except Refused as exc:
                out.append(Candidate(path, mood, digest, "refused", reason=str(exc)))
    seen: dict[str, Path] = {}
    for index, item in enumerate(
        out
    ):  # the same file twice in the folders: only the first is new
        if item.state == "new" and item.sha256 in seen:
            out[index] = Candidate(
                item.path, item.mood, item.sha256, "refused",
                reason=f"the same file as {seen[item.sha256].name}",
            )  # fmt: skip
        elif item.state == "new":
            seen[item.sha256] = item.path
    return out, problems
