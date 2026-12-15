"""The intro goes out with music under it (ADR 0046): the mixed video is the intro, the video
without music is kept, and music that fails (the QA, the model, a cap) never fails the spawn."""

from pathlib import Path
from uuid import uuid4

import pytest

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import BudgetExceeded
from genai_social.music.config import load_music_config
from genai_social.music.service import MixedVideo, MixRequest, MusicFailed
from genai_social.spawn.calls import SpawnsPaused
from genai_social.spawn.intro import IntroPlan, IntroShot
from tests.spawn_helpers import Lab, form, run

MIXED, MASTER = "media://" + "3" * 36 + ".mp4", "media://" + "4" * 36 + ".mp4"
PLAN = IntroPlan(
    setting="a street",
    shots=(
        IntroShot(prompt="a close-up", says="Ha! Hello.", duration_s=5),
        IntroShot(prompt="a medium shot", says="I am lost.", duration_s=5),
        IntroShot(prompt="a wide shot", says="", duration_s=5),
    ),
)


class FakeMusic:
    def __init__(self, error: Exception | None = None) -> None:
        self.requests: list[MixRequest] = []
        self.error = error

    async def add_music(self, request: MixRequest) -> MixedVideo:
        self.requests.append(request)
        if self.error:
            raise self.error
        return MixedVideo(MIXED, MASTER, uuid4(), 3.0)


def ready(tmp_path: Path, music: FakeMusic):  # type: ignore[no-untyped-def]
    lab = Lab(tmp_path)
    lab.spawner.music_for = lambda run_id: music  # type: ignore[assignment,return-value]
    made = run(lab.spawner.new(form()))
    run(lab.spawner.looks(made))
    run(lab.spawner.pick(made, 1))
    run(lab.spawner.angles(made))
    return lab, made


def test_the_intro_is_the_mix_and_the_master_is_kept(tmp_path: Path) -> None:
    music = FakeMusic()
    lab, made = ready(tmp_path, music)
    run(lab.spawner.intro(made, silent=True, plan=PLAN))
    assert made.intro is not None
    assert made.intro.media_uri == MIXED and made.intro.master_uri == MASTER
    [request] = music.requests
    assert request.video_uri != MIXED and request.speaks is False  # silent: music only
    assert request.mood == load_music_config().mood_for_beat("reveal")
    assert request.work_key == f"spawn/{made.run_id}/intro/0"
    assert [s.length_s for s in request.shots] == [5, 5, 5]


def test_the_shots_that_speak_are_told_to_the_mix(tmp_path: Path) -> None:
    music = FakeMusic()
    lab, made = ready(tmp_path, music)
    clip = tmp_path / "voice.wav"
    clip.write_bytes(b"RIFF....WAVE")
    run(lab.spawner.attach_voice(made, clip, "x"))
    run(lab.spawner.intro(made, plan=PLAN))
    [request] = music.requests
    assert request.speaks is True
    assert [s.speaks for s in request.shots] == [True, True, False]


def test_a_mix_that_fails_its_qa_never_fails_the_spawn_the_intro_goes_without_music(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Elias's intro was paid for, then refused twice by the QA, and the spawn failed: now the
    video without music is the intro, and the log says so."""
    for error in (
        MusicFailed("the music didn't pass its QA"),
        StepFailed("the music model refused"),
        BudgetExceeded("the cap"),
    ):
        lab, made = ready(tmp_path / type(error).__name__, FakeMusic(error))
        run(lab.spawner.intro(made, silent=True, plan=PLAN))
        assert made.intro is not None
        assert made.intro.media_uri != MIXED and made.intro.master_uri == ""
    assert "the intro goes without music" in caplog.text


def test_a_paused_switch_still_pauses_the_phase_instead_of_dropping_the_music(
    tmp_path: Path,
) -> None:
    lab, made = ready(tmp_path, FakeMusic(SpawnsPaused("off")))
    with pytest.raises(SpawnsPaused):
        run(lab.spawner.intro(made, silent=True, plan=PLAN))
    assert made.intro is None


def test_without_music_the_intro_is_as_the_model_made_it(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    run(lab.spawner.looks(made))
    run(lab.spawner.pick(made, 1))
    run(lab.spawner.angles(made))
    run(lab.spawner.intro(made, silent=True, plan=PLAN))
    assert made.intro is not None and made.intro.master_uri == ""
