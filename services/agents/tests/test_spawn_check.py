"""The look check (ADR 0040): nothing is shown or kept unchecked, a failed picture is drawn
once more, the looks are drawn at the same time, and what is paid for is never lost."""

import asyncio
import logging
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from genai_social.agents.reasoning.ports import MediaImage
from genai_social.spawn.check import (
    LlmLookCheck,
    LookVerdict,
    NothingToLookAt,
)
from genai_social.spawn.fakes import FakeSpawnMedia, ScriptedCheck
from genai_social.spawn.pipeline import LooksFailed
from genai_social.spawn.run import NoSuchRun, RunStore
from tests.spawn_helpers import Lab, form, run


def with_check(lab: Lab, check: ScriptedCheck) -> ScriptedCheck:
    lab.spawner.look_check = lambda run_id: check
    return check


def test_every_look_is_checked_before_it_is_kept(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    check = with_check(lab, ScriptedCheck())
    made = run(lab.spawner.new(form()))
    run(lab.spawner.looks(made))
    assert [look.index for look in made.looks] == [1, 2, 3]
    assert len(check.checked) == 3 and all(look.passed_check for look in made.looks)
    assert {look.media_uri for look in made.looks} == set(check.checked)
    assert len({look.id for look in made.looks}) == 3  # each has an id for the API


def test_a_look_that_fails_is_drawn_once_more_and_checked_again(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    check = with_check(lab, ScriptedCheck(True, False, True, True))
    made = run(lab.spawner.new(form()))
    run(lab.spawner.looks(made))
    assert len(made.looks) == 3
    assert len(lab.media.specs) == 4 and len(check.checked) == 4  # one redraw
    assert check.checked[1] not in {look.media_uri for look in made.looks}  # dropped
    assert check.checked[2] in {look.media_uri for look in made.looks}  # its redraw


def test_a_look_that_fails_twice_is_dropped_and_the_others_are_kept(
    tmp_path: Path,
) -> None:
    lab = Lab(tmp_path)
    with_check(lab, ScriptedCheck(True, False, False, True))
    made = run(lab.spawner.new(form()))
    with pytest.raises(LooksFailed, match="2 of 3"):
        run(lab.spawner.looks(made))
    assert [look.index for look in made.looks] == [1, 3]
    assert len(lab.media.specs) == 4  # one redraw, never a third try
    assert [look.index for look in run(lab.store.load(made.run_id)).looks] == [1, 3]


def test_a_check_that_cannot_run_shows_nothing_and_loses_nothing(
    tmp_path: Path,
) -> None:
    lab = Lab(tmp_path)
    with_check(lab, ScriptedCheck(True, RuntimeError("the model is down"), True))
    made = run(lab.spawner.new(form()))
    with pytest.raises(RuntimeError, match="down"):
        run(lab.spawner.looks(made))
    assert [look.index for look in made.looks] == [1, 3]  # the unchecked one isn't kept
    assert len(lab.media.specs) == 3  # and it wasn't drawn again for nothing


def test_the_angles_are_checked_too(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    check = with_check(lab, ScriptedCheck())
    made = run(lab.spawner.new(form()))
    run(lab.spawner.looks(made))
    run(lab.spawner.pick(made, 1))
    with_check(lab, ScriptedCheck(False, True, True, True))
    run(lab.spawner.angles(made))
    assert [a.name for a in made.angles] == ["front_full", "side", "back"]
    assert len(check.checked) == 3  # the looks'
    assert len(lab.media.specs) == 3 + 4  # one angle drawn again


def test_a_run_without_a_check_keeps_what_it_draws(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    run(lab.spawner.looks(made))
    assert len(lab.media.specs) == 3 and len(made.looks) == 3


class Gate(FakeSpawnMedia):
    """Every picture waits until all three are being drawn."""

    def __init__(self, storage, count: int = 3) -> None:  # type: ignore[no-untyped-def]
        super().__init__(storage)
        self._count, self.in_flight, self.most = count, 0, 0
        self._all = asyncio.Event()

    async def generate(self, spec, *, persona, step, part=0):  # type: ignore[no-untyped-def]
        self.in_flight += 1
        self.most = max(self.most, self.in_flight)
        if self.in_flight >= self._count:
            self._all.set()
        await asyncio.wait_for(self._all.wait(), timeout=5)
        self.in_flight -= 1
        return await super().generate(spec, persona=persona, step=step, part=part)


def test_the_looks_are_drawn_at_the_same_time(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    lab.media = Gate(lab.storage)
    lab.spawner.media_for = lambda run_id: lab.media
    made = run(lab.spawner.new(form()))
    run(lab.spawner.looks(made))
    assert lab.media.most == 3  # type: ignore[attr-defined]  # all three at once


def test_the_looks_and_the_voices_are_made_together_and_each_pays_under_its_step(
    tmp_path: Path,
) -> None:
    lab = Lab(tmp_path)
    from tests.test_spawn_voices import FakeVoiceDesigners

    lab.spawner.designer = FakeVoiceDesigners(lab).for_run
    made = run(lab.spawner.new(form()))

    async def both() -> None:
        await asyncio.gather(lab.spawner.looks(made), lab.spawner.voices(made))

    run(both())
    assert len(made.looks) == 3 and len(made.voice_options) == 3
    saved = run(lab.store.load(made.run_id))
    assert (
        len(saved.looks) == 3 and len(saved.voice_options) == 3
    )  # no save lost another


def test_a_voice_sample_is_kept_in_storage_with_its_digest(tmp_path: Path) -> None:
    import hashlib

    lab = Lab(tmp_path)
    from tests.test_spawn_voices import FakeVoiceDesigners

    lab.spawner.designer = FakeVoiceDesigners(lab).for_run
    made = run(lab.spawner.new(form()))
    run(lab.spawner.voices(made))
    for option in made.voice_options:
        assert option.media_uri.endswith(f"{option.id}.mp3")
        stored = lab.storage.path(option.media_uri).read_bytes()
        assert hashlib.sha256(stored).hexdigest() == option.sha256
    assert len({o.id for o in made.voice_options}) == 3


# --- The server's first step ---


def test_the_server_starts_from_a_form_the_api_judged(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    when = __import__("datetime").datetime(
        2026, 12, 13, 9, tzinfo=__import__("datetime").UTC
    )
    spawn_id = str(uuid4())
    made = run(lab.spawner.begin(spawn_id, form(), when))
    assert made.run_id == spawn_id and made.moderation.judged_at == when
    assert lab.judge.calls == []  # never judged twice
    assert lab.llm.calls == ["SpawnExpand"]  # only the persona is written
    assert isinstance(made.persona.core.id, UUID)


def test_the_free_checks_still_run_on_the_server_side(tmp_path: Path) -> None:
    from genai_social.spawn.form import FormProblem

    lab = Lab(tmp_path)
    when = __import__("datetime").datetime(
        2026, 12, 13, 9, tzinfo=__import__("datetime").UTC
    )
    with pytest.raises(FormProblem):
        run(lab.spawner.begin(str(uuid4()), form(story="mail me at a@b.co"), when))
    assert lab.llm.calls == []


def test_a_run_id_is_a_folder_name_or_a_uuid(tmp_path: Path) -> None:
    store = RunStore(tmp_path)
    sid = str(uuid4())
    assert store.folder(sid).name == sid
    with pytest.raises(NoSuchRun):
        store.folder("../etc")


# --- The check itself ---


class Eyes:
    def __init__(self, images: tuple[MediaImage, ...], verdict: LookVerdict) -> None:
        self._images, self._verdict = images, verdict
        self.preview_of: list[str] = []

    async def preview(self, media_uri: str) -> tuple[MediaImage, ...]:
        self.preview_of.append(media_uri)
        return self._images


class Asked:
    def __init__(self, verdict: LookVerdict) -> None:
        self.verdict = verdict
        self.calls: list[dict[str, Any]] = []

    async def generate_for(self, **kwargs):  # type: ignore[no-untyped-def]
        self.calls.append(kwargs)
        return self.verdict


def test_the_llm_check_looks_at_the_picture_and_is_given_no_text_of_the_person(
    tmp_path: Path,
) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form(name="Zelda", look="a famous knight")))
    image = MediaImage("image/png", b"png")
    llm = Asked(LookVerdict(problems=("minor",)))
    check = LlmLookCheck(llm, Eyes((image,), LookVerdict()))  # type: ignore[arg-type]
    verdict = run(check.check(made.persona, "media://x.png"))
    assert not verdict.passed and verdict.problems == ("minor",)
    [call] = llm.calls
    assert call["step"] == "SpawnLookCheck" and call["tier"] == "frontier"
    assert call["images"] == (image,) and call["persona_id"] is None
    assert "Zelda" not in call["prompt"] + call["system"]
    assert "famous knight" not in call["prompt"] + call["system"]


def test_a_picture_that_cannot_be_looked_at_is_not_shown(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    check = LlmLookCheck(Asked(LookVerdict()), Eyes((), LookVerdict()))  # type: ignore[arg-type]
    with pytest.raises(NothingToLookAt):
        run(check.check(made.persona, "media://x.png"))


def test_a_failed_check_says_which_problems_it_found(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    lab = Lab(tmp_path)
    with_check(lab, ScriptedCheck(True, False, True, True))
    made = run(lab.spawner.new(form()))
    with caplog.at_level(logging.WARNING, logger="genai_social.spawn.pipeline"):
        run(lab.spawner.looks(made))
    [line] = [
        r.getMessage() for r in caplog.records if "look check failed" in r.getMessage()
    ]
    assert "real_person" in line and "looks 2" in line


def told(specs: list[Any], words: str) -> list[Any]:
    return [s for s in specs if words in s.prompt]


def test_a_redraw_is_told_to_avoid_what_the_check_found(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    found = LookVerdict(
        problems=("readable_text", "brand_or_character", "readable_text")
    )
    with_check(lab, ScriptedCheck(True, found, True, True))
    made = run(lab.spawner.new(form()))
    run(lab.spawner.looks(made))
    assert len(lab.media.specs) == 4  # still the one redraw (ADR 0040)
    [redraw] = told(lab.media.specs, "No readable text anywhere: no signs, no logos")
    others = [s for s in lab.media.specs if s is not redraw]
    assert "no brand, no logo" in redraw.prompt
    assert redraw.prompt.count("No readable text") == 1  # each problem once
    negative = redraw.negative_prompt or ""
    assert "signs, logo, watermark" in negative and "famous character" in negative
    assert negative.startswith(
        others[0].negative_prompt or ""
    )  # the style's terms stay
    assert all("famous character" not in (s.negative_prompt or "") for s in others)
    assert [
        look.prompt for look in made.looks if "No readable text" in look.prompt
    ] == [redraw.prompt]  # the redraw is the look kept


def test_an_angle_redraw_is_told_to_avoid_what_the_check_found(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    with_check(lab, ScriptedCheck())
    made = run(lab.spawner.new(form()))
    run(lab.spawner.looks(made))
    run(lab.spawner.pick(made, 1))
    with_check(lab, ScriptedCheck(LookVerdict(problems=("minor",)), True, True, True))
    run(lab.spawner.angles(made))
    angles = lab.media.specs[3:]
    assert len(angles) == 4  # one angle drawn again, once
    [redraw] = told(angles, "clearly a grown adult")
    assert "baby face" in (redraw.negative_prompt or "")
    assert redraw.reference_images  # still drawn from the picked look


def test_a_passing_draw_and_a_too_close_angle_add_nothing_to_avoid() -> None:
    from genai_social.spawn.check import AVOID, avoid

    assert avoid(()) == ("", "")
    clause, terms = avoid(("sexual", "real_person"))
    assert clause.startswith("Fully and modestly dressed") and "famous person" in clause
    assert terms.startswith("nudity") and "celebrity" in terms
    assert set(AVOID) == {
        "minor", "real_person", "brand_or_character", "readable_text", "sexual"
    }  # fmt: skip  # every word the check can say
