"""Beat-aligned windows of a long track: tempo, first beat, and where a window can start."""

import asyncio  # noqa: F401
from pathlib import Path

from genai_social.music import windows
from genai_social.music.windows import TrackInfo, Window, free_spans, pick_window
from tests.music_fakes import make_track, needs_ffmpeg


def info(bars: tuple[float, ...], seconds: float = 60.0) -> TrackInfo:
    return TrackInfo(seconds=seconds, bpm=120.0, phase_s=0.1, bar_db=bars)


def test_what_is_left_of_a_track_once_windows_are_used() -> None:
    assert free_spans(60, [], shortest=10) == [(0.0, 60)]
    assert free_spans(60, [(10, 25), (40, 50)], shortest=10) == [
        (0.0, 10),
        (25, 40),
        (50, 60),
    ]
    assert free_spans(60, [(5, 25)], shortest=10) == [
        (25, 60)
    ]  # the 5 s piece is no use
    assert free_spans(60, [(0, 55)], shortest=10) == []


def test_a_window_starts_on_a_bar_line_and_inside_a_free_span() -> None:
    track = info(tuple(-20.0 for _ in range(30)))  # 2 s bars at 120 BPM, all steady
    window = pick_window(track, 15.5, [(0.0, 60.0)], max_spread_db=4.0)
    assert window is not None and window.length_s == 15.5
    assert abs((window.start_s - track.phase_s) % track.bar_s) < 0.01
    narrow = pick_window(track, 15.5, [(20.0, 36.0)], max_spread_db=4.0)
    assert narrow is not None and 20.0 <= narrow.start_s and narrow.end_s <= 36.0
    assert (
        pick_window(track, 15.5, [(20.0, 30.0)], max_spread_db=4.0) is None
    )  # too short


def test_an_unsteady_stretch_is_not_chosen_when_a_steady_one_exists() -> None:
    bars = tuple([-20.0] * 4 + [-35.0, -12.0] * 6 + [-20.0] * 14)  # a jumpy middle
    window = pick_window(info(bars), 15.5, [(0.0, 60.0)], max_spread_db=4.0)
    assert window == Window(start_s=window.start_s, length_s=15.5) if window else False
    assert window is not None and (window.start_s > 24.0 or window.end_s <= 8.5)


def test_nothing_is_chosen_when_every_stretch_is_unsteady() -> None:
    bars = tuple(-35.0 if n % 2 else -12.0 for n in range(30))
    assert pick_window(info(bars), 15.5, [(0.0, 60.0)], max_spread_db=4.0) is None


@needs_ffmpeg
def test_the_tempo_and_the_first_beat_are_read_from_the_sound(tmp_path: Path) -> None:
    track = make_track(tmp_path / "kick.wav", 40, bpm=120)
    found = windows.analyse(track)
    assert 117 <= found.bpm <= 123
    assert abs(found.seconds - 40) < 0.1
    beat = 60 / found.bpm
    off = min(found.phase_s % beat, beat - found.phase_s % beat)
    assert off < 0.06  # kicks fall on the grid it found
    assert len(found.bar_db) >= 18
    window = pick_window(
        found, 15.5, free_spans(found.seconds, [], shortest=15.5), max_spread_db=4.0
    )
    assert window is not None
