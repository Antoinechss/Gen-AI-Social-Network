"""Music under a post's video happens in the Generate step (ADR 0046): the video without music is kept,
a photo gets none, a failed mix is retried, and the story's beat sets the mood."""

import asyncio
from dataclasses import replace
from uuid import uuid4

import pytest

from genai_social.agents.reasoning.context import PipelineContext, StepFailed
from genai_social.agents.reasoning.pipeline import build_pipeline, run_pipeline
from genai_social.agents.reasoning.ports import BudgetExceeded, PipelineDeps
from genai_social.agents.schemas.drafting import PostDraft
from genai_social.music.service import MixedVideo, MixRequest, MusicFailed
from tests.fakes import FakeDeps
from tests.helpers import EMBODIED, THIRD_CHARACTER, monologue, setup

MIXED, MASTER = "media://" + "1" * 36 + ".mp4", "media://" + "2" * 36 + ".mp4"


class FakeMusic:
    def __init__(self, error: Exception | None = None) -> None:
        self.requests: list[MixRequest] = []
        self.error = error

    async def add_music(self, request: MixRequest) -> MixedVideo:
        self.requests.append(request)
        if self.error:
            raise self.error
        return MixedVideo(MIXED, MASTER, uuid4(), 12.0)


def run_with(fakes: FakeDeps, music: FakeMusic):  # type: ignore[no-untyped-def]
    deps: PipelineDeps = replace(fakes.deps, music=music)
    steps = build_pipeline(EMBODIED, deps)
    return asyncio.run(run_pipeline(steps, PipelineContext(persona=EMBODIED)))


def video_run(
    narration: str | None = monologue(
        "I took the wrong tram again. It was packed, so I just laughed."
    ),
):  # type: ignore[no-untyped-def]
    fakes = setup(EMBODIED, PostDraft(caption="c", narration=narration, duration_s=25))
    music = FakeMusic()
    return fakes, music, run_with(fakes, music)


def test_a_video_goes_out_with_music_under_it() -> None:
    _, music, result = video_run()
    assert result.status == "submitted"
    assert result.context.media_uri == MIXED  # what is reviewed and published
    [request] = music.requests
    assert request.video_uri != MIXED and request.speaks is True
    assert request.persona is EMBODIED


def test_the_music_is_told_where_each_shot_speaks_and_that_the_last_one_does_too() -> (
    None
):
    """It was a silent last shot (ADR 0046): speech now runs to the end (ADR 0079)."""
    fakes, music, _ = video_run()
    [request] = music.requests
    assert [round(s.start_s) for s in request.shots] == sorted(
        {round(s.start_s) for s in request.shots}
    )
    assert all(s.speaks for s in request.shots)
    assert sum(s.length_s for s in request.shots) == 25
    spec = fakes.media.specs[0]
    assert spec.shots[-1].says and spec.narration_script


def test_a_video_nobody_speaks_in_is_music_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fakes = setup(
        THIRD_CHARACTER, PostDraft(caption="c", narration=None, duration_s=25)
    )

    async def cannot_narrate(persona: object) -> bool:
        return False  # no voice that can speak: an ambient video

    monkeypatch.setattr(fakes.media, "can_narrate", cannot_narrate)
    music = FakeMusic()
    deps: PipelineDeps = replace(fakes.deps, music=music)
    steps = build_pipeline(THIRD_CHARACTER, deps)
    result = asyncio.run(run_pipeline(steps, PipelineContext(persona=THIRD_CHARACTER)))
    assert result.status == "submitted"
    [request] = music.requests
    assert request.speaks is False and all(not s.speaks for s in request.shots)


def test_the_story_beat_sets_the_mood() -> None:
    _, music, result = video_run()
    plan = result.context.plan
    assert plan is not None
    from genai_social.music.config import load_music_config

    assert music.requests[0].mood == load_music_config().mood_for_beat(plan.beat)


def test_the_run_key_is_the_work_the_mix_is_for() -> None:
    _, music, _ = video_run()
    assert (
        music.requests[0].work_key == f"local/{EMBODIED.core.id}"
    )  # a run outside Temporal


def test_music_that_fails_never_fails_the_post_it_goes_out_without_music(
    caplog: pytest.LogCaptureFixture,
) -> None:
    for error in (
        MusicFailed("the music didn't pass its QA: ducking"),
        StepFailed("the music model refused"),
        BudgetExceeded("the daily budget"),
    ):
        fakes = setup(
            EMBODIED,
            PostDraft(
                caption="c",
                narration=monologue(
                    "I took the wrong tram again. It was packed, so I just laughed."
                ),
                duration_s=25,
            ),
        )
        result = run_with(fakes, FakeMusic(error))
        assert result.status == "submitted" and result.context.media_uri != MIXED
    assert "published without music" in caplog.text


def test_without_a_music_service_the_video_is_posted_as_the_model_made_it() -> None:
    fakes = setup(
        EMBODIED,
        PostDraft(
            caption="c",
            narration=monologue(
                "I took the wrong tram again. It was packed, so I just laughed."
            ),
            duration_s=25,
        ),
    )
    steps = build_pipeline(EMBODIED, fakes.deps)
    result = asyncio.run(run_pipeline(steps, PipelineContext(persona=EMBODIED)))
    assert result.status == "submitted" and result.context.media_uri != MIXED
