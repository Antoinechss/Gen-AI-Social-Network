"""Every video has a breath (ADR 0057): a shot of 3 to 5 s where nobody speaks and something
happens, and the plan names the mood of the music."""

import asyncio
from dataclasses import replace
from typing import Any, get_args

import pytest

from genai_social.agents.media_limits import load_video_limits
from genai_social.agents.reasoning.context import PipelineContext
from genai_social.agents.reasoning.drafting_steps import ShotDraft, fit_durations
from genai_social.agents.reasoning.llm_output import (
    OutputValidationError,
    validate_with_retries,
)
from genai_social.agents.reasoning.pipeline import build_pipeline, run_pipeline
from genai_social.agents.schemas.drafting import PostDraft
from genai_social.agents.schemas.loop import MusicEnergy, MusicMood
from genai_social.music.config import ENERGIES, music_config
from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.intro import IntroPlan
from tests.helpers import EMBODIED, SPOKEN_LINE, setup
from tests.helpers import plan as make_plan
from tests.test_music_posting import FakeMusic

LIMITS = load_video_limits()
INTRO = load_spawn_config().intro


def shots(*seconds: int) -> tuple[ShotDraft, ...]:
    return tuple(
        ShotDraft(prompt=f"shot {n}", duration_s=s) for n, s in enumerate(seconds)
    )


def test_the_silent_shot_is_kept_between_3_and_5_seconds_when_the_lengths_are_evened_out() -> (
    None
):
    found = fit_durations(shots(8, 8, 9), 25, 3, 10, (3, 5))
    assert sum(s.duration_s for s in found) == 25
    assert 3 <= found[-1].duration_s <= 5
    assert all(3 <= s.duration_s <= 10 for s in found)
    without = fit_durations(shots(8, 8, 9), 25, 3, 10)
    assert without[-1].duration_s > 5  # as before for a video with no narration


def test_a_video_with_speech_needs_one_silent_shot_of_the_right_length() -> None:
    assert LIMITS.silent_shot_problems([(8, True), (9, True), (8, False)])
    assert LIMITS.silent_shot_problems([(8, True), (13, True), (4, False)]) == []
    assert LIMITS.silent_shot_problems([(10, True), (4, False), (10, True)]) == []
    assert LIMITS.silent_shot_problems([(10, True), (5, False), (10, True)])
    assert (
        LIMITS.silent_shot_problems([(12, False), (13, False)]) == []
    )  # nobody speaks at all


def run_video(*responses: Any) -> FakeMusic:
    fakes = setup(
        EMBODIED,
        PostDraft(caption="c", narration=SPOKEN_LINE, duration_s=25),
        *responses,
    )
    music = FakeMusic()
    deps = replace(fakes.deps, music=music)
    asyncio.run(
        run_pipeline(build_pipeline(EMBODIED, deps), PipelineContext(persona=EMBODIED))
    )
    return music


def test_a_posts_speech_runs_to_the_end_with_no_silent_shot() -> None:
    """It was a silent last shot of 3 to 5 s (ADR 0057): the owner heard 4 s of silence
    at the end of a clip (ADR 0079)."""
    [request] = run_video().requests
    assert all(s.speaks for s in request.shots)
    assert sum(s.length_s for s in request.shots) == 25


def plan_shots(*parts: tuple[int, str]) -> dict[str, Any]:
    return {
        "setting": "a street",
        "shots": [
            {"prompt": f"standing at a corner {n}", "says": says, "duration_s": s}
            for n, (s, says) in enumerate(parts)
        ],
    }


def validate(answer: dict[str, Any]) -> IntroPlan:
    async def complete(prompt: str) -> Any:
        return answer

    return asyncio.run(
        validate_with_retries(complete, "plan", IntroPlan, {"intro": INTRO})
    )


def test_an_intro_needs_a_silent_shot_of_3_to_5_seconds() -> None:
    long_silent = plan_shots((3, "Hello."), (3, "I am here."), (3, "Hm."), (6, ""))
    with pytest.raises(OutputValidationError):
        validate(long_silent)
    good = plan_shots((3, "Hello."), (3, "I am here."), (5, "Hm."), (4, ""))
    assert len(validate(good).shots) == 4


def test_the_plans_music_moods_are_the_banks_folders() -> None:
    assert set(get_args(MusicMood)) == set(music_config().bank.moods)
    assert get_args(MusicEnergy) == ENERGIES


def test_the_plans_mood_is_the_music_asked_for_and_the_story_beat_is_the_fallback() -> (
    None
):
    asked = make_plan().model_copy(update={"music": "romantic"})
    [request] = run_video(asked).requests
    assert request.bank_mood == "romantic"
    [request] = run_video(make_plan().model_copy(update={"beat": "mishap"})).requests
    assert request.bank_mood == music_config().bank.mood_for_beat("mishap") == "funny"
