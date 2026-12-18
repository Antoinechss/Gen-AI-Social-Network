"""The music bank's free part (ADR 0057): what is read from a file, what is refused and why, and
what the import command does."""

import asyncio
import subprocess
from collections import Counter
from dataclasses import replace
from pathlib import Path
from uuid import UUID

import pytest

from genai_social.media.storage import LocalMediaStorage
from genai_social.music import bank
from genai_social.music.bank_import import run_import
from genai_social.music.config import music_config
from tests.music_fakes import make_track, needs_ffmpeg

CONFIG = music_config().bank


def to_mp3(
    source: Path, target: Path, *, quiet_intro_s: float = 0.0, gain_db: float = 0
) -> Path:
    chain = f"volume={gain_db}dB"
    if quiet_intro_s:
        chain += f",volume='if(lt(t,{quiet_intro_s}),0.2,1)':eval=frame"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(source), "-af", chain, str(target)],
        check=True,
    )
    return target


@pytest.fixture(scope="module")
def song(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """55 s at 120 BPM (2 s bars), a quiet first 10 s, then a steady groove."""
    folder = tmp_path_factory.mktemp("bank")
    wav = make_track(folder / "kick.wav", 55, bpm=120, rate=11025)
    return to_mp3(wav, folder / "song.mp3", quiet_intro_s=10)


class MemoryBank:
    def __init__(self) -> None:
        self.tracks: list[bank.BankTrack] = []

    async def hashes(self) -> set[str]:
        return {t.sha256 for t in self.tracks}

    async def add(self, track: bank.BankTrack) -> bool:
        if track.sha256 in await self.hashes():
            return False
        self.tracks.append(track)
        return True

    async def set_energy(self, sha256: str, energy: str) -> bool:
        found = [t for t in self.tracks if t.sha256 == sha256]
        self.tracks = [
            replace(t, energy=energy) if t.sha256 == sha256 else t for t in self.tracks
        ]
        return bool(found)


def test_strong_sections_skip_the_intro_and_a_quiet_stretch() -> None:
    bars = (-30.0,) * 3 + (-14.0,) * 10 + (-28.0,) * 2 + (-14.0,) * 2 + (-13.0,) * 6
    sections = bank.strong_sections(bars, 0.5, 2.0, CONFIG)
    # The 10 loud bars after the 4-bar intro window (bar 3 is the intro's), the 2-bar blip is too short.
    assert sections[0][0] == pytest.approx(0.5 + 4 * 2.0)
    assert all(end - start >= CONFIG.strong_min_bars * 2.0 for start, end in sections)
    assert len(sections) == 2


def test_the_best_start_is_a_bar_that_lifts_after_quieter_ones() -> None:
    bars = (-30.0,) * 4 + (-13.0,) * 5 + (-9.0,) + (-12.0,) * 8
    sections = bank.strong_sections(bars, 0.0, 2.0, CONFIG)
    starts = bank.best_starts(bars, 0.0, 2.0, 120.0, sections, CONFIG)
    # The strongest lift is the music coming in after the quiet intro (30 dB up), then the -9 dB bar.
    assert starts[0] == 8.0 and 18.0 in starts
    assert len(set(starts)) == len(starts)


def test_no_start_is_given_without_room_for_a_video() -> None:
    bars = (-30.0,) * 4 + (
        -12.0,
    ) * 8  # strong from 8 s to 24 s: a 120 s track has room, 30 s doesn't
    sections = bank.strong_sections(bars, 0.0, 2.0, CONFIG)
    assert bank.best_starts(bars, 0.0, 2.0, 30.0, sections, CONFIG) == ()


@needs_ffmpeg
def test_a_song_is_read_for_tempo_loudness_and_strong_sections(song: Path) -> None:
    found = bank.analyse_file(song, CONFIG)
    assert 117 <= found.bpm <= 123
    assert found.seconds == pytest.approx(55, abs=0.5)
    assert found.lufs < 0 and found.true_peak_db < 3
    assert (
        found.strong
        and found.strong[0][0] >= found.phase_s + CONFIG.intro_bars * found.bar_s - 0.01
    )
    assert found.starts and all(
        s >= found.phase_s + CONFIG.intro_bars * found.bar_s - 0.01
        for s in found.starts
    )
    assert all(s + CONFIG.room_s <= found.seconds for s in found.starts)


@needs_ffmpeg
def test_broken_short_silent_and_other_files_are_refused_with_a_reason(
    tmp_path: Path, song: Path
) -> None:
    garbage = tmp_path / "garbage.mp3"
    garbage.write_bytes(b"this is not music at all" * 100)
    with pytest.raises(bank.Refused, match="isn't an MP3"):
        bank.analyse_file(garbage, CONFIG)
    wav = make_track(tmp_path / "kick.wav", 20, rate=11025)
    short = to_mp3(wav, tmp_path / "short.mp3")
    with pytest.raises(bank.Refused, match="under the 45 s minimum"):
        bank.analyse_file(short, CONFIG)
    quiet = to_mp3(song, tmp_path / "quiet.mp3", gain_db=-80)
    with pytest.raises(bank.Refused, match="silent"):
        bank.analyse_file(quiet, CONFIG)
    with pytest.raises(bank.Refused, match="isn't an MP3"):
        bank.analyse_file(wav, CONFIG)


def folders(root: Path, song: Path) -> None:
    (root / "1 party").mkdir(parents=True)
    (root / "2 sunny").mkdir()
    (root / "notes").mkdir()
    (root / "1 party" / "Big Night - Someone.mp3").write_bytes(song.read_bytes())
    (root / "2 sunny" / "same file again.mp3").write_bytes(song.read_bytes())
    (root / "2 sunny" / "broken.mp3").write_bytes(b"ID3" + b"\x00" * 300)
    (root / "notes" / "readme.txt").write_text("not a mood")


@needs_ffmpeg
def test_a_dry_run_changes_nothing_and_says_what_it_would_do(
    tmp_path: Path, song: Path
) -> None:
    root = tmp_path / "music"
    said: list[str] = []
    folders(root, song)
    store = MemoryBank()
    storage = LocalMediaStorage(tmp_path / "media")
    code = asyncio.run(
        run_import(root, CONFIG, storage, store, apply=False, say=said.append)
    )
    text = "\n".join(said)
    assert code == 1  # a file was refused
    assert "1 new (party 1)" in text and "REFUSED  2 sunny/broken.mp3" in text
    assert "the same file as Big Night - Someone.mp3" in text
    assert "folder 'notes' is not a mood" in text and "a dry run" in text
    assert store.tracks == [] and not (tmp_path / "media").exists()


@needs_ffmpeg
def test_an_import_keeps_the_mood_and_the_file_name_and_is_repeatable(
    tmp_path: Path, song: Path
) -> None:
    root = tmp_path / "music"
    said: list[str] = []
    folders(root, song)
    store, storage = MemoryBank(), LocalMediaStorage(tmp_path / "media")
    asyncio.run(run_import(root, CONFIG, storage, store, apply=True, say=said.append))
    assert [(t.mood, t.source_name) for t in store.tracks] == [
        ("party", "Big Night - Someone.mp3")
    ]
    track = store.tracks[0]
    assert storage.path(track.media_uri).stat().st_size == song.stat().st_size
    assert UUID(track.media_uri.removeprefix("media://").removesuffix(".mp3"))
    again: list[str] = []
    asyncio.run(run_import(root, CONFIG, storage, store, apply=True, say=again.append))
    assert len(store.tracks) == 1 and "imported 0" in again
    assert any("known" in line for line in again)
    assert len(list((tmp_path / "media").glob("*.mp3"))) == 1  # no stray copy


def test_a_mood_folder_needs_one_of_the_banks_moods() -> None:
    assert bank.FOLDER.match("1 party") and bank.FOLDER.match("7 action")
    assert bank.FOLDER.match("party") is None  # the number is what marks a mood folder
    assert Counter(CONFIG.moods)["party"] == 1


# --- Energy (ADR 0057, amended 2026-12-18) ---


def test_energy_counts_a_point_for_the_tempo_and_one_for_the_strong_level() -> None:
    e = CONFIG.energy
    assert e.of(e.high_from_bpm, e.high_from_db) == "high"
    assert e.of(e.calm_below_bpm - 1, e.calm_below_db - 1) == "calm"
    assert e.of(e.high_from_bpm, e.calm_below_db - 1) == "medium"  # they cancel out
    assert e.of(e.calm_below_bpm, e.calm_below_db) == "medium"  # at the limits: neither
    assert e.of(e.high_from_bpm + 10, e.calm_below_db) == "high"


def test_the_strong_level_is_the_mean_of_the_strong_bars_only() -> None:
    a = bank.Analysis(
        seconds=60.0, bpm=120.0, phase_s=0.0, lufs=-14.0, true_peak_db=-1.0,
        bar_db=(-30.0,) * 4 + (-10.0,) * 8 + (-20.0,) * 4, strong=((8.0, 24.0),),
        starts=(8.0,),
    )  # fmt: skip
    assert bank.strong_db(a) == pytest.approx(-10.0)


@needs_ffmpeg
def test_the_dry_run_shows_each_files_energy_and_the_split_per_mood(
    tmp_path: Path, song: Path
) -> None:
    root = tmp_path / "music"
    said: list[str] = []
    folders(root, song)
    asyncio.run(
        run_import(root, CONFIG, LocalMediaStorage(tmp_path / "m"), MemoryBank(),
                   apply=False, say=said.append)
    )  # fmt: skip
    line = next(s for s in said if "Big Night" in s)
    assert "strong level" in line and "energy " in line
    assert any(s.startswith("  party: calm ") for s in said)


@needs_ffmpeg
def test_the_owner_overrides_one_files_energy_by_name_even_once_imported(
    tmp_path: Path, song: Path
) -> None:
    root = tmp_path / "music"
    folders(root, song)
    store, storage = MemoryBank(), LocalMediaStorage(tmp_path / "media")
    said: list[str] = []
    asyncio.run(
        run_import(root, CONFIG, storage, store, apply=True, say=said.append,
                   energies={"Big Night - Someone": "high"})
    )  # fmt: skip
    assert store.tracks[0].energy == "high"
    assert any("your override; measured" in s for s in said) or any(
        "energy high" in s for s in said
    )
    again: list[str] = []
    asyncio.run(
        run_import(root, CONFIG, storage, store, apply=True, say=again.append,
                   energies={"Big Night - Someone.mp3": "calm"})
    )  # fmt: skip
    assert store.tracks[0].energy == "calm" and "imported 0" in again
    wrong: list[str] = []
    code = asyncio.run(
        run_import(root, CONFIG, storage, store, apply=True, say=wrong.append,
                   energies={"Nobody.mp3": "high", "Big Night - Someone": "loud"})
    )  # fmt: skip
    assert code == 1 and store.tracks[0].energy == "calm"
    assert any("no such file" in s for s in wrong) and any(
        "must be one of" in s for s in wrong
    )


# --- Tracks without a steady beat (ADR 0057, amended 2026-12-18) ---


def hits(path: Path, seconds: float = 70.0, every_s: float = 5.3) -> Path:
    """A tone struck every `every_s` seconds and fading in between: no beat a grid can find."""
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
         f"aevalsrc='0.5*sin(2*PI*220*t)*exp(-1.2*mod(t\\,{every_s}))':s=22050:d={seconds}",
         str(path)],
        check=True,
    )  # fmt: skip
    return path


def test_a_swell_is_a_rise_after_a_quieter_stretch_after_the_intro() -> None:
    levels: tuple[float, ...] = (
        (-20.0,) * 4 + (-40.0,) * 20 + (-22.0,) + (-38.0,) * 9 + (-24.0,) + (-23.0,)
    )
    levels += (-40.0,) * 10 + (-30.0,) + (-40.0,) * 80
    # The loud start (0 s) is the intro; 12 s rises 18 dB, 17 s 14 dB and 17.5 s (closer than
    # 2 s to it) is dropped; 23 s rises only 10 dB, still a swell, last.
    assert bank.swells(levels, 80.0, CONFIG) == (12.0, 17.0, 23.0)
    # A swell needs `room_s` of track after it.
    assert bank.swells(levels, 12.0 + CONFIG.room_s, CONFIG) == (12.0,)


def test_a_track_without_a_beat_counts_no_tempo_point_for_its_energy() -> None:
    e = CONFIG.energy
    assert e.of(None, e.high_from_db) == "high"
    assert e.of(None, e.calm_below_db - 1) == "calm"
    assert e.of(None, (e.calm_below_db + e.high_from_db) / 2) == "medium"


def test_a_files_mood_is_its_folders() -> None:
    root = Path("/music")
    assert bank.mood_of(root / "6 emotional" / "a.mp3", CONFIG) == "emotional"
    assert bank.mood_of(root / "7 suspense" / "sub" / "a.mp3", CONFIG) == "suspense"
    assert bank.mood_of(root / "notes" / "a.mp3", CONFIG) is None


@needs_ffmpeg
def test_only_emotional_and_suspense_take_a_track_without_a_beat(
    tmp_path: Path,
) -> None:
    track = hits(tmp_path / "hits.mp3")
    with pytest.raises(
        bank.Refused, match="no steady beat found.*emotional and suspense"
    ):
        bank.analyse_file(track, CONFIG, "party")
    with pytest.raises(bank.Refused, match="no steady beat"):
        bank.analyse_file(track, CONFIG)
    found = bank.analyse_file(track, CONFIG, "emotional")
    assert not found.beat and found.bpm == 0 and found.bar_s == bank.BLOCK_S
    assert found.tempo == "no steady beat"
    assert found.strong == ((CONFIG.no_beat.intro_s, pytest.approx(70.0, abs=0.1)),)
    # Every start is the block a hit falls in (each 5.3 s), after the intro, with room after it.
    assert found.starts and all(
        CONFIG.no_beat.intro_s <= s <= 70.0 - CONFIG.room_s for s in found.starts
    )
    for start in found.starts:
        hit = round(start / 5.3) * 5.3
        assert 0 <= hit - start < bank.BLOCK_S + 1e-6
    assert len(found.bar_db) == int(70.0 / bank.BLOCK_S)


@needs_ffmpeg
def test_the_dry_run_says_a_track_has_no_beat_and_counts_its_swells(
    tmp_path: Path,
) -> None:
    root = tmp_path / "music"
    (root / "6 emotional").mkdir(parents=True)
    (root / "1 party").mkdir()
    hits(root / "6 emotional" / "Slow Hits.mp3")
    hits(root / "1 party" / "Not A Party.mp3", every_s=5.2)
    said: list[str] = []
    asyncio.run(
        run_import(root, CONFIG, LocalMediaStorage(tmp_path / "m"), MemoryBank(),
                   apply=False, say=said.append)
    )  # fmt: skip
    text = "\n".join(said)
    assert (
        "Slow Hits.mp3: 70 s, no steady beat" in text and "swells to start on" in text
    )
    assert "REFUSED  1 party/Not A Party.mp3: no strong section" in text
