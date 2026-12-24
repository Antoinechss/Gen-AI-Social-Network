"""The clip fixes of ADR 0079: speech runs to the end, a rider's seat is said, and a bad
shot is made again on its own and spliced in."""

import pytest

from genai_social.agents.media_limits import load_video_limits
from genai_social.agents.reasoning.drafting_steps import CLIP_RULES, split_narration
from genai_social.agents.schemas.drafting import ShotDraft, seat_problem
from genai_social.media.frames import quiet_stretches, splice_graph

LIMITS = load_video_limits()


def test_a_post_video_speaks_51_to_67_words_and_every_shot_speaks() -> None:
    assert (LIMITS.min_spoken_words(25), LIMITS.max_spoken_words(25)) == (51, 67)
    assert not LIMITS.silent_last
    [short] = LIMITS.speech_problems(40, 0, 0, 25)
    assert "runs to the end" in short and "at least 51" in short
    assert LIMITS.speech_problems(55, 8, 0, 25) == []
    [silent] = LIMITS.speech_problems(55, 8, 1, 25)
    assert "every shot speaks" in silent
    shots = tuple(ShotDraft(prompt=f"s{n}", duration_s=3) for n in range(8))
    words = " ".join(f"word{n}," for n in range(55))
    split = split_narration(shots, words, silent_last=LIMITS.silent_last)
    assert all(s["says"] for s in split)


@pytest.mark.parametrize(
    "shown",
    [
        "Elias sitting in the cab, watching the lights slide past",
        "Elias in the taxi, phone in hand",
        "He gets into a yellow cab",
    ],
)
def test_a_rider_must_be_given_a_seat(shown: str) -> None:
    problem = seat_problem(shown)
    assert problem is not None and "back seat" in problem


@pytest.mark.parametrize(
    "shown",
    [
        "Elias sitting in the cab back seat, hands on knees",
        "Aerial of a yellow cab crossing the Manhattan Bridge at night",
        "Cab stopping on a dark street, Elias stepping out onto the pavement",
        "Inside the car, Mara drives fast",
        "A man sits on a bench by a parked car",
        "Airplane wing in dark sky, seen from his window seat",
        "Elias riding the subway home, standing by the doors",
    ],
)
def test_a_shot_that_says_the_seat_or_shows_no_rider_passes(shown: str) -> None:
    assert seat_problem(shown) is None


def test_the_shots_are_told_to_say_who_drives() -> None:
    assert "back seat" in CLIP_RULES and "never behind the wheel" in CLIP_RULES


def test_quiet_stretches_are_read_from_ffmpeg_and_one_open_at_the_end_runs_to_it() -> (
    None
):
    log = (
        "[silencedetect @ 0x1] silence_start: -0.02\n"
        "[silencedetect @ 0x1] silence_end: 0.886 | silence_duration: 0.9\n"
        "[silencedetect @ 0x1] silence_start: 11.848934\n"
        "[silencedetect @ 0x1] silence_end: 14.776689 | silence_duration: 2.9\n"
        "[silencedetect @ 0x1] silence_start: 20.804875\n"
    )
    assert quiet_stretches(log, 25.04) == (
        (0.0, 0.886),
        (11.848934, 14.776689),
        (20.804875, 25.04),
    )


def test_a_splice_keeps_what_is_before_and_after_the_shot() -> None:
    middle = splice_graph(25, 12, 15, 720, 1280)
    assert middle.count("concat=n=3") == 1 and "trim=0:3," in middle
    assert "[0:v]trim=0:12," in middle and "[0:v]trim=start=15," in middle
    assert "scale=720:1280" in middle and "apad=whole_dur=3" in middle
    first = splice_graph(25, 0, 3, 720, 1280)
    assert "concat=n=2" in first and "[0:v]trim=0:0" not in first
    last = splice_graph(25, 21, 25, 720, 1280)
    assert "concat=n=2" in last and "trim=start=25" not in last


def test_a_retake_is_sent_as_one_short_take_and_priced_as_such(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from genai_social.agents.reasoning.context import StepFailed
    from genai_social.media.client import Asset
    from tests.test_media_client import attempt, narration_lab

    lab, spec = narration_lab(tmp_path)
    retake = spec.model_copy(
        update={
            "duration_s": 3.0,
            "shots": (),
            "retake": True,
            "narration_script": "We go now.",
        }
    )
    attempt(lab, retake)
    body = lab.provider.submits[-1].body or {}
    assert body["duration"] == 3 and "multi_prompt" not in body
    assert '@Element1 says: "We go now."' in body["prompt"]
    pictures = [Asset(tmp_path / n, n.encode()) for n in ("front", "side")]
    with pytest.raises(StepFailed, match="lasts 3 to 10 s"):
        lab.client._video(  # type: ignore[attr-defined]
            retake.model_copy(update={"duration_s": 12.0}), pictures, "voice"
        )
