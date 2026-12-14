"""The mix and its QA gate: the voice must be clearly on top, or the mix is refused (ADR 0046)."""

from pathlib import Path

from genai_social.music import mixer
from genai_social.music.audio import lufs, probe_seconds
from genai_social.music.config import load_music_config
from genai_social.music.mixer import Shot, choose_gate, speech_map, timeline_map
from tests.music_fakes import make_track, make_video, needs_ffmpeg

CONFIG = load_music_config()
SHOTS = (Shot(0, 5, True), Shot(5, 5, True), Shot(10, 5, False))


def test_the_speech_map_merges_pauses_and_adds_a_little_room() -> None:
    quiet, loud = -60.0, -20.0
    frames = (
        [loud] * 20 + [quiet] * 6 + [loud] * 20 + [quiet] * 40
    )  # a 0.3 s pause inside
    found = speech_map(frames, 6.3, CONFIG)
    assert len(found) == 1  # the short pause is kept inside the speech
    assert found[0][0] == 0.0 and 2.2 <= found[0][1] <= 2.7


def test_the_plans_timeline_is_the_fallback_when_detection_disagrees() -> None:
    timeline = timeline_map(SHOTS, 15.0, CONFIG)
    assert (
        timeline[-1][1] == 10.9
    )  # the last speaking shot ends at 10 s, ducked 0.9 s longer
    agree, why = choose_gate([(0.0, 10.5)], timeline, 15.0)
    assert agree == [(0.0, 10.5)] and why == "detected speech map"
    gate, why = choose_gate([], timeline, 15.0)  # nothing heard though the plan speaks
    assert gate == timeline and why.startswith("plan timeline (fallback")
    gate, why = choose_gate(
        [(11.0, 14.0)], timeline, 15.0
    )  # speech where the plan has none
    assert gate == timeline and "fallback" in why


@needs_ffmpeg
def test_music_goes_under_speech_and_swells_only_where_nobody_speaks(
    tmp_path: Path,
) -> None:
    video = make_video(tmp_path / "v.mp4", 15, [(0.0, 8.0)])
    music = make_track(tmp_path / "m.wav", 30)
    out = tmp_path / "out.mp4"
    report = mixer.mix(video, music, out, shots=SHOTS, speaks=True, config=CONFIG)
    assert report.ok, report.failures()
    assert report.gate == "detected speech map"
    assert report.speech and report.speech[0][1] < 9.0
    assert (
        report.silent and report.silent[-1][1] >= 14.9
    )  # the silent tail is where it swells
    assert abs(probe_seconds(out) - 15) < 0.2
    loudness, peak = lufs(out)
    assert -15 <= loudness <= -13 and peak <= -0.9
    assert report.checks["duck depth in speech (dB)"].value >= 12.5
    assert report.checks["voice minus music, mean (dB)"].value >= 15


@needs_ffmpeg
def test_a_mix_where_the_voice_is_not_clearly_on_top_is_refused(tmp_path: Path) -> None:
    video = make_video(tmp_path / "v.mp4", 15, [(0.0, 8.0)])
    music = make_track(tmp_path / "m.wav", 30)
    weak = CONFIG.model_copy(
        update={"mix": CONFIG.mix.model_copy(update={"duck_db": 2.0})}
    )  # hardly ducks
    report = mixer.mix(
        video, music, tmp_path / "out.mp4", shots=SHOTS, speaks=True, config=weak
    )
    assert not report.ok
    assert any("duck depth" in f or "voice minus music" in f for f in report.failures())


@needs_ffmpeg
def test_a_video_with_no_speech_gets_music_alone_without_ducking(
    tmp_path: Path,
) -> None:
    video = make_video(
        tmp_path / "v.mp4", 15, [], audio=False
    )  # no audio stream at all
    music = make_track(tmp_path / "m.wav", 30)
    report = mixer.mix(
        video,
        music,
        tmp_path / "out.mp4",
        shots=(Shot(0, 15, False),),
        speaks=False,
        config=CONFIG,
    )
    assert report.ok, report.failures()
    assert report.gate == "no speech" and report.speech == []
    assert "duck depth in speech (dB)" not in report.checks
    assert -15 <= lufs(tmp_path / "out.mp4")[0] <= -13


@needs_ffmpeg
def test_a_plan_that_speaks_over_a_silent_video_is_refused(tmp_path: Path) -> None:
    video = make_video(
        tmp_path / "v.mp4", 15, []
    )  # silent audio, though the plan has speech
    music = make_track(tmp_path / "m.wav", 30)
    report = mixer.mix(
        video, music, tmp_path / "out.mp4", shots=SHOTS, speaks=True, config=CONFIG
    )
    assert (
        not report.ok and "plan timeline" in report.gate
    )  # it fell back to the plan, then had no speech to check
