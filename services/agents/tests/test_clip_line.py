"""The line a voice clip says (ADR 0051, 0082): long enough for a clip that can be kept,
written to a word count the model is told and code checks, and checked again before any clip
is paid for. $0: fake models only."""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from pydantic import BaseModel, ValidationError

from genai_social.agents.reasoning.llm_output import validate_with_retries
from genai_social.settings import Settings
from genai_social.spawn.config import ClipVoiceConfig, load_spawn_config
from genai_social.spawn.estimate import estimate
from genai_social.spawn.pipeline import StepError
from genai_social.spawn.voice_line import (
    CLIP_SYSTEM,
    ClipLine,
    clip_line_fits,
    target_words,
    write_clip_line,
)
from tests.factories import embodied_module, make_persona
from tests.spawn_helpers import form, run
from tests.test_spawn_clip import clip_lab

VOICE = load_spawn_config().voice
CLIP = VOICE.clip
OLD_FALLBACK = (  # the 6 s clips' line: 19 words, under 5 s of speech in the lab
    "Oh, you found me! Come on in, grab a seat, because I have so much to tell you today."
)


def words(n: int) -> str:
    return " ".join(["go"] * n) + "."


def line(text: str) -> str:
    return ClipLine.model_validate({"text": text}, context={"voice": VOICE}).text


class Scripted:
    """A model that answers these texts in turn, through the real retry loop: what it is
    told back after each wrong answer is kept."""

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []
        self.systems: list[str] = []

    async def generate_for[T: BaseModel](
        self,
        *,
        persona_id: UUID | None,
        profile: str,
        step: str,
        tier: Any,
        system: str,
        prompt: str,
        output_type: type[T],
        validation_context: Mapping[str, object] | None = None,
        images: Sequence[Any] = (),
    ) -> T:
        self.systems.append(system)

        async def complete(asked: str) -> dict[str, str]:
            self.prompts.append(asked)
            return {"text": self.answers.pop(0)}

        return await validate_with_retries(
            complete, prompt, output_type, validation_context
        )


# --- The range ---


def test_the_range_asks_for_its_middle_and_says_it_in_the_prompt() -> None:
    assert target_words(VOICE) == 27
    system = CLIP_SYSTEM.format(
        character="", target=27, low=24, high=30, seconds=CLIP.seconds
    )
    assert "exactly 27 words" in system and "fewer than 24" in system
    assert "more than\n30" in system


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"line_min_words": 18}, "under 6.0 s"),
        ({"line_max_words": 40}, "don't fit"),
        ({"fallback_line": OLD_FALLBACK}, "fallback line has 19 words"),
        ({"words_per_s": (4.0, 3.2)}, "slowest, fastest"),
    ],
)
def test_a_range_that_cant_give_a_clip_to_keep_is_refused_at_load(
    change: dict[str, object], problem: str
) -> None:
    with pytest.raises(ValidationError, match=problem):
        ClipVoiceConfig.model_validate({**CLIP.model_dump(), **change})


# --- What the model writes ---


def test_a_line_in_the_range_is_kept_as_it_is() -> None:
    assert line(words(25)) == words(25)


def test_a_line_too_long_loses_its_last_sentences() -> None:
    long = f"{words(10)} {words(10)} {words(8)} {words(6)}"  # 34 words, 4 sentences
    assert line(long) == f"{words(10)} {words(10)} {words(8)}"  # 28


def test_a_line_that_cant_be_cut_says_how_far_off_it_is() -> None:
    with pytest.raises(ValidationError, match="31 words: 1 too many, write 27"):
        line(words(31))  # one sentence
    with pytest.raises(ValidationError, match="19 words: 5 too few, write 27"):
        line(OLD_FALLBACK)


def test_the_model_is_told_the_count_and_the_next_answer_is_kept() -> None:
    model = Scripted(words(19), words(26))
    said = run(write_clip_line(model, *_persona_and_form(), VOICE))  # type: ignore[arg-type]
    assert said == words(26)
    assert "exactly 27 words" in model.systems[0]
    assert "5 too few, write 27" in model.prompts[1]


def test_lines_like_the_labs_fit_at_once() -> None:
    """The model wrote 25, 29 and 30 words in the lab: each is a line now."""
    for n in (25, 29, 30):
        model = Scripted(f"{words(12)} {words(n - 12)}")
        said = run(write_clip_line(model, *_persona_and_form(), VOICE))  # type: ignore[arg-type]
        assert clip_line_fits(said, VOICE)
        assert len(model.prompts) == 1


def test_no_valid_line_gives_the_fallback_which_fits() -> None:
    model = Scripted(words(5), words(5), words(5))
    said = run(write_clip_line(model, *_persona_and_form(), VOICE))  # type: ignore[arg-type]
    assert said == CLIP.fallback_line and clip_line_fits(said, VOICE)


# --- Before a clip is paid for ---


def test_an_old_line_is_written_again_before_the_clip(tmp_path: Path) -> None:
    made, spawn = clip_lab(tmp_path)
    run(made.spawner.pick(spawn, 1))
    spawn.voice_text = OLD_FALLBACK  # a run from before the 10 s clips (Yanis's)
    settings = Settings(llm_backend="litellm", media_backend="fal", spawn_voice="kling")
    lines = estimate("voices", spawn, load_spawn_config(), settings)
    assert lines[0].what == "write the line the clip says"

    run(made.spawner.voices(spawn))

    assert spawn.voice_text != OLD_FALLBACK and clip_line_fits(spawn.voice_text, VOICE)
    [(prompt, _, seconds)] = made.media.clips
    assert f'"{spawn.voice_text}"' in prompt and seconds == 10
    assert made.llm.calls.count("SpawnVoiceLine") == 1


def test_no_clip_is_paid_for_a_line_that_cant_be_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made, spawn = clip_lab(tmp_path)
    run(made.spawner.pick(spawn, 1))

    async def short(*_: object) -> str:
        return words(10)

    monkeypatch.setattr("genai_social.spawn.pipeline.write_clip_line", short)
    with pytest.raises(StepError, match="enough speech"):
        run(made.spawner.voices(spawn))
    assert made.media.clips == []


def _persona_and_form() -> tuple[Any, Any]:
    return make_persona(embodied_module()), form()
