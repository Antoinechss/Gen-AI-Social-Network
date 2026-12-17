"""The line the voice samples say (ADR 0036): written for the character, never a generic text,
and a model failure never stops the voices. And the owner's own command for new voices."""

import asyncio
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import BaseModel, ValidationError

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import LLMTier, MediaImage
from genai_social.settings import Settings
from genai_social.spawn import redo_voices
from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.fakes import FAKE_VOICE_LINE
from genai_social.spawn.run import NoSuchRun
from genai_social.spawn.voice_line import (
    UNSTEADY,
    VoiceLine,
    names_accent,
    prompt_for,
    write_line,
)
from tests.spawn_helpers import Lab, form, run

CONFIG = load_spawn_config().voice


class Says:
    """An LLM that answers with the text it is given (or fails)."""

    def __init__(self, text: str | Exception) -> None:
        self.text = text
        self.asked: list[dict[str, Any]] = []

    async def generate_for[T: BaseModel](
        self,
        *,
        persona_id: UUID | None,
        profile: str,
        step: str,
        tier: LLMTier,
        system: str,
        prompt: str,
        output_type: type[T],
        validation_context: Mapping[str, object] | None = None,
        images: Sequence[MediaImage] = (),
    ) -> T:
        self.asked.append(
            {"step": step, "tier": tier, "system": system, "prompt": prompt}
        )
        if isinstance(self.text, Exception):
            raise self.text
        return output_type.model_validate({"text": self.text})


def line_of(persona_form: Any, llm: Says, tmp_path: Path) -> str:
    made = run(Lab(tmp_path).spawner.new(persona_form))
    return asyncio.run(write_line(llm, made.persona, persona_form, CONFIG))  # type: ignore[arg-type]


def test_the_line_comes_from_the_persona_and_the_start_of_the_story(
    tmp_path: Path,
) -> None:
    text = (
        "Okay, so, I took the wrong tram again, and honestly? The view was better. " * 4
    )
    llm = Says(text.strip())
    persona_form = form()
    assert line_of(persona_form, llm, tmp_path) == text.strip()
    [asked] = llm.asked
    assert (asked["step"], asked["tier"]) == ("SpawnVoiceLine", "cheap")
    assert persona_form.story in asked["prompt"]
    # The file's softened tendencies, never the form's own words (ADR 0054).
    assert persona_form.personality not in asked["prompt"]
    assert "Tendencies, not constants: curious" in asked["prompt"]
    assert "real person" in asked["system"] and "brand" in asked["system"]
    assert str(CONFIG.line_min_chars) in asked["system"]


def test_no_valid_line_means_the_neutral_text_and_never_a_failed_voice(
    tmp_path: Path,
) -> None:
    for answer in (
        "too short",
        "x" * (CONFIG.line_max_chars + 1),
        StepFailed("no valid VoiceLine"),
    ):
        assert line_of(form(), Says(answer), tmp_path) == CONFIG.text


def test_the_sample_is_20_to_25_seconds_steady_with_no_laughs_or_hesitations() -> None:
    """The video model's voice is made from it, and its guide asks for a steady sample."""
    assert (CONFIG.line_min_chars, CONFIG.line_max_chars) == (290, 350)
    steady = "I took the long way home, and I am glad that I did. " * 6
    context = {"voice": CONFIG}
    assert VoiceLine.model_validate({"text": steady}, context=context)
    for unsteady in (
        "Ha! " + steady,
        steady.replace("I took", "Um, I took", 1),
        steady.replace("glad", "... glad", 1),
        steady + " Hahaha!",
        steady.replace("I took", "Uh, I took", 1),
    ):
        with pytest.raises(ValidationError, match="say it plainly"):
            VoiceLine(text=unsteady)
    for length in ("Too short to carry a voice.", steady * 2):
        with pytest.raises(ValidationError, match="between 290 and 350"):
            VoiceLine.model_validate({"text": length}, context=context)
    assert not UNSTEADY.search(CONFIG.text) and not UNSTEADY.search(FAKE_VOICE_LINE)
    assert "The harbour has a hum." and not UNSTEADY.search("The harbour has a hum.")


def test_a_line_with_an_address_or_markup_is_not_valid() -> None:
    ok = "Honestly, I did not plan any of this. " * 4
    assert VoiceLine(text=ok).text.startswith("Honestly")
    for bad in (
        ok + "see www.example.com",
        ok + "write me at a@b.co",
        ok + "@someone",
        ok + "[laughs]",
        ok + "call 555 123 4567",
    ):
        with pytest.raises(ValidationError):
            VoiceLine(text=bad)


def test_the_fake_line_fits_the_configured_length() -> None:
    assert CONFIG.line_min_chars <= len(FAKE_VOICE_LINE) <= CONFIG.line_max_chars
    assert CONFIG.line_min_chars <= len(CONFIG.text) <= CONFIG.line_max_chars


def test_which_voice_lines_name_an_accent() -> None:
    named = (
        "soft scottish accent",
        "with a brazilian lilt",
        "A SOUTHERN drawl",
        "his accent is gone",
    )
    for line in named:
        assert names_accent(line, CONFIG), line
    plain = (
        "bright, quick, laughs at herself",
        "warm, low, unhurried",
        "dreamy, slow and low",
    )
    for line in plain:
        assert not names_accent(line, CONFIG), line
    assert not names_accent("indiana jones", CONFIG)  # a word, not part of one


def test_the_prompt_for_the_line_has_no_one_elses_words(tmp_path: Path) -> None:
    made = run(Lab(tmp_path).spawner.new(form()))
    assert prompt_for(made.persona, made.form).startswith(
        f"Character: {made.form.name}"
    )


# --- the owner's command ---


class FakeQueue:
    def __init__(self, result: str = "queued") -> None:
        self.result = result
        self.asked: list[tuple[UUID, datetime]] = []

    async def request_voices(self, spawn_id: UUID, now: datetime) -> str:
        self.asked.append((spawn_id, now))
        return self.result


def command(
    tmp_path: Path, *argv: str, queue: FakeQueue | None = None, missing: bool = False
) -> tuple[int, list[str], FakeQueue]:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    queue = queue or FakeQueue()
    lines: list[str] = []

    async def load(run_id: str) -> Any:
        if missing:
            raise NoSuchRun(run_id)
        return made

    code = asyncio.run(
        redo_voices.run(
            queue,  # type: ignore[arg-type]
            load,
            Settings(llm_backend="fake", media_backend="fal"),  # type: ignore[arg-type]
            lab.config,
            [str(uuid4()), *argv],
            lines.append,
            lambda: datetime(2026, 12, 15, tzinfo=UTC),
        )
    )
    return code, lines, queue


def test_the_command_prints_the_estimate_and_queues_nothing_without_go(
    tmp_path: Path,
) -> None:
    code, lines, queue = command(tmp_path)
    text = "\n".join(lines)
    assert code == 0 and queue.asked == []
    assert "estimated total: USD 0.1330" in text  # the worst case of the voice calls
    assert "Nothing was queued" in text


def test_the_command_queues_it_with_go_and_says_why_not(tmp_path: Path) -> None:
    code, lines, queue = command(tmp_path, "--go")
    assert code == 0 and len(queue.asked) == 1 and "queued" in lines[-1]
    code, lines, _ = command(tmp_path, "--go", queue=FakeQueue("no_tries_left"))
    assert code == 1 and "no new voices left" in lines[-1]
    code, lines, _ = command(tmp_path, missing=True)
    assert code == 1 and lines == ["no such spawn"]
