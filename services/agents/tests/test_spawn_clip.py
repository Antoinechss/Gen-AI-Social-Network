"""A voice from a clip of the genial speaking (ADR 0051): the speech taken out of the video,
the clips a run makes, and what each call sends. $0."""

import math
import subprocess
from array import array
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from genai_social.agents.schemas.archetypes import FICTIONAL_PERSON
from genai_social.media.client import WORK_KEY
from genai_social.media.storage import LocalMediaStorage
from genai_social.settings import Settings
from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.estimate import estimate, total
from genai_social.spawn.fakes import FakeVoiceDesigner, fake_speech
from genai_social.spawn.pipeline import StepError
from genai_social.spawn.run import SpawnRun
from genai_social.spawn.speech import extract_speech, speech_span
from tests.music_fakes import needs_ffmpeg
from tests.spawn_helpers import Lab, form, run
from tests.test_spawn_media import MP4, PNG, VIDEO_ANSWER, lab

CONFIG = load_spawn_config()
RATE = 8000


def sound(*parts: tuple[float, bool]) -> array[int]:
    """(seconds, speaking) one after the other: a tone for speech, nothing for silence."""
    samples = array("h")
    for seconds, speaking in parts:
        for i in range(int(seconds * RATE)):
            samples.append(int(8000 * math.sin(i / 3)) if speaking else 0)
    return samples


# --- The speech ---


def test_the_silence_at_both_ends_is_cut() -> None:
    start, end, speech = speech_span(sound((1, False), (4, True), (1, False)), RATE)
    assert speech == pytest.approx(4, abs=0.05)
    assert (start, end) == pytest.approx((0.9, 5.1), abs=0.05)


def test_a_long_pause_is_not_speech_and_a_short_one_is() -> None:
    short = speech_span(sound((2, True), (0.4, False), (2, True)), RATE)[2]
    long = speech_span(sound((2, True), (1.5, False), (2, True)), RATE)[2]
    assert short == pytest.approx(4.4, abs=0.05)
    assert long == pytest.approx(4.0, abs=0.05)


def test_a_silent_clip_has_no_speech() -> None:
    assert speech_span(sound((6, False)), RATE) == (0.0, 6.0, 0.0)
    assert speech_span(array("h"), RATE) == (0.0, 0.0, 0.0)


@needs_ffmpeg
def test_ffmpeg_takes_the_speech_out_of_a_video(tmp_path: Path) -> None:
    video, out = tmp_path / "clip.mp4", tmp_path / "speech.mp3"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=72x128:d=8",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=220:duration=5.5",
            "-af",
            "adelay=1000,apad=whole_dur=8",
            "-shortest",
            str(video),
        ],
        check=True,
    )
    assert extract_speech(video, out) == pytest.approx(5.5, abs=0.2)
    assert out.stat().st_size > 1000


# --- A run ---


def clip_lab(tmp_path: Path, seconds: float = 7.2) -> tuple[Lab, SpawnRun]:
    """A new run of a clip spawn, its looks made and one picked."""
    made = Lab(tmp_path)
    made.spawner.voice_kind = "clip"
    made.spawner.speech = fake_speech(seconds)
    made.spawner.designer = lambda run_id: FakeVoiceDesigner(made.store.folder(run_id))
    spawn = run(made.spawner.new(form()))
    run(made.spawner.looks(spawn))
    return made, spawn


def test_a_clip_is_made_from_the_picked_look(tmp_path: Path) -> None:
    made, spawn = clip_lab(tmp_path)
    with pytest.raises(StepError, match="picked look"):
        run(made.spawner.voices(spawn))
    run(made.spawner.pick(spawn, 2))

    run(made.spawner.voices(spawn))

    [(prompt, start, seconds)] = made.media.clips
    assert start == spawn.looks[1].media_uri and seconds == 10
    assert f'"{spawn.voice_text}"' in prompt and "no music" in prompt
    assert CONFIG.voice.clip.deliveries[0] in prompt
    assert "A 24-year-old woman" in prompt and "bright, quick" in prompt
    [option] = spawn.voice_options
    assert option.keepable and option.video_uri and option.sha256
    assert option.seconds == 7.2 and option.media_uri.endswith(".mp3")


def test_each_new_clip_has_another_delivery_and_the_earlier_ones_stay(
    tmp_path: Path,
) -> None:
    made, spawn = clip_lab(tmp_path)
    run(made.spawner.pick(spawn, 1))
    run(made.spawner.voices(spawn))
    first = spawn.voice_options[0]
    with pytest.raises(StepError, match="--again"):
        run(made.spawner.voices(spawn))
    run(made.spawner.voices(spawn, again=True))
    run(made.spawner.voices(spawn, again=True))
    with pytest.raises(StepError, match="3 clips"):
        run(made.spawner.voices(spawn, again=True))

    assert len(made.media.clips) == 3 and spawn.voice_options[0] == first
    for (prompt, _, _), delivery in zip(
        made.media.clips, CONFIG.voice.clip.deliveries, strict=True
    ):
        assert delivery in prompt
    assert [o.index for o in spawn.voice_options] == [1, 2, 3]
    assert made.llm.calls.count("SpawnVoiceLine") == 1  # one line for all


def test_a_phase_run_again_makes_no_second_clip(tmp_path: Path) -> None:
    made, spawn = clip_lab(tmp_path)
    run(made.spawner.pick(spawn, 1))
    run(made.spawner.voices(spawn, again=True, attempt=4))
    run(made.spawner.voices(spawn, again=True, attempt=4))
    assert len(made.media.clips) == 1 and len(spawn.voice_options) == 1


def test_too_little_speech_is_shown_and_never_picked(tmp_path: Path) -> None:
    made, spawn = clip_lab(tmp_path, seconds=3.2)
    run(made.spawner.pick(spawn, 1))
    run(made.spawner.voices(spawn))
    [option] = spawn.voice_options
    assert not option.keepable
    with pytest.raises(StepError, match="too little speech"):
        run(made.spawner.pick_voice(spawn, 1))
    assert spawn.voice is None


def test_a_picked_clip_is_the_voice_and_it_is_created_once_asked(
    tmp_path: Path,
) -> None:
    made, spawn = clip_lab(tmp_path)
    run(made.spawner.pick(spawn, 1))
    run(made.spawner.voices(spawn))
    run(made.spawner.pick_voice(spawn, 1))
    assert made.spawner.clip_sha256(spawn) == spawn.voice_options[0].sha256
    assert made.media.voices == []  # picking creates nothing
    run(made.spawner.ensure_voice(spawn))
    assert made.media.voices == [spawn.persona.core.handle]


def test_a_run_of_samples_asks_the_media_for_no_clip(tmp_path: Path) -> None:
    made = Lab(tmp_path)
    made.spawner.designer = lambda run_id: FakeVoiceDesigner(made.store.folder(run_id))
    spawn = run(made.spawner.new(form()))
    made.spawner.voice_kind = "clip"  # the setting changed: the run keeps its kind
    run(made.spawner.voices(spawn))
    run(made.spawner.ensure_voice(spawn))
    assert len(spawn.voice_options) == 3
    assert made.media.clips == [] and made.media.voices == []


# --- What is sent and what it costs ---


def test_the_clip_request_starts_from_the_look_and_names_no_voice(
    tmp_path: Path,
) -> None:
    made = lab(tmp_path, result=[VIDEO_ANSWER], files=[MP4])
    storage = LocalMediaStorage(tmp_path / "media")
    with storage.incoming() as path:
        Path(path).write_bytes(PNG)
        start = storage.save(path, f"{uuid4()}.png")

    async def clip() -> str:
        return await made.client.voice_clip(
            f"A cartoon ({FICTIONAL_PERSON}) says hello.",
            start=start,
            seconds=6,
            persona=made.persona,
            step="SpawnVoiceClip",
        )

    token = WORK_KEY.set("spawn/x/voices0/clip")
    try:
        first, again = run(clip()), run(clip())  # the same work: one job
    finally:
        WORK_KEY.reset(token)

    assert first == again and first.endswith(".mp4")
    [sent] = made.provider.submits
    assert sent.body is not None
    assert sent.body["start_image_url"].startswith("data:image/png")
    assert (sent.body["duration"], sent.body["resolution"]) == (6, "720p")
    assert sent.body["aspect_ratio"] == "9:16"
    assert not {"elements", "voice_id", "multi_prompt"} & sent.body.keys()


def test_the_estimate_of_a_clip_and_the_limits_that_cover_it() -> None:
    settings = Settings(llm_backend="litellm", media_backend="fal", spawn_voice="kling")
    lines = estimate("voices", None, CONFIG, settings)
    assert [line.count for line in lines] == [1, 1]
    assert lines[1].total_usd == Decimal("1.570")
    assert total(lines) < 2
    assert (settings.spawn_cap_usd, settings.spawn_hold_usd) == (
        Decimal("9.5"),
        Decimal("3.10"),
    )
    assert settings.spawn_voice != Settings().spawn_voice == "elevenlabs"
