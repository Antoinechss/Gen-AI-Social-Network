"""The voice step (ADR 0036): eleven-v3 makes the samples, the spawner picks one, Qwen only
if eleven-v3 fails, and nothing here approves a voice (ADR 0020)."""

import asyncio
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from genai_social.llm.gate import SpendGate
from genai_social.llm.metering import PaidCalls
from genai_social.llm.prices import load_price_book
from genai_social.media.config import load_media_config
from genai_social.media.http import NotSent
from genai_social.settings import Settings
from genai_social.spawn.__main__ import parse_args, run_command
from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.estimate import estimate
from genai_social.spawn.fakes import FAKE_VOICE_LINE, FakeVoiceDesigner
from genai_social.spawn.pipeline import StepError
from genai_social.spawn.run import RunStore
from genai_social.spawn.voices import (
    FalVoiceDesigner,
    MaybeSent,
    audios_of,
    body_for,
    previews_of,
    saved_voice_of,
)
from tests.fakes import FakeLedger, FakePersonas, FakeTracer
from tests.media_fakes import KEY, FakeProvider, answer, fal_provider
from tests.spawn_helpers import FORM, Lab, form, run

PACE = load_spawn_config().voice.default_pace
STEADY = load_spawn_config().voice.steady

NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)
MEDIA = load_media_config("fal").provider
ELEVEN = MEDIA.voice_design or ""
QWEN = MEDIA.voice_design_fallback or ""


def previews(count: int) -> Any:
    return answer(
        200,
        {
            "text": "x",
            "voice_id": "saved-1",
            "previews": [
                {
                    "audio": {"url": f"https://v3.fal.media/{n}.mp3"},
                    "generated_voice_id": f"preview-{n}",
                }
                for n in range(count)
            ],
        },
    )


QWEN_ANSWER = answer(200, {"audio": {"url": "https://v3.fal.media/q.mp3"}})


def convert(source: Path, target: Path) -> float:
    target.write_bytes(b"mp3 " + source.read_bytes())
    return 14.0


class Studio:
    def __init__(
        self, folder: Path, provider: FakeProvider, cap: str | None = None
    ) -> None:
        self.folder = folder / "20261213-120000-abcd"
        self.provider = provider
        self.ledger = FakeLedger()
        prices = load_price_book()
        self.calls = PaidCalls(
            ledger=self.ledger,
            prices=prices,
            personas=FakePersonas(),
            tracer=FakeTracer(),
            daily_budget_eur=Decimal(100),
            weekly_media_budget_eur=Decimal(100),
            usd_to_eur=Decimal(1),
            clock=lambda: NOW,
            gate=None if cap is None else SpendGate(cap),
        )
        self.designer = FalVoiceDesigner(
            self.folder, provider, SecretStr(KEY), self.calls, prices,
            models=(ELEVEN, QWEN), convert=convert, poll_s=0.001, clock=lambda: NOW,
        )  # fmt: skip

    def design(self, attempt: int = 0, limit: int = 3) -> Any:
        text = load_spawn_config().voice.text
        return asyncio.run(
            self.designer.design(
                "bright, quick, laughs at herself, slightly breathless",
                text,
                attempt=attempt,
                limit=limit,
            )
        )


def studio(folder: Path, cap: str | None = None, **provider: Any) -> Studio:
    provider = {"result": [previews(3)], "files": [b"sound"]} | provider
    return Studio(folder, fal_provider(**provider), cap)


# --- config ---


def test_the_models_are_in_config_and_eleven_is_the_first() -> None:
    assert "eleven-v3" in ELEVEN and "qwen" in QWEN
    assert "minimax" not in ELEVEN + QWEN  # dropped
    config = load_spawn_config().voice
    assert config.samples == 3 and 100 <= len(config.text) <= 1000


def test_each_model_gets_its_own_request_and_answer_shape() -> None:
    eleven = body_for(ELEVEN, "a voice that is warm", "t" * 100)
    assert eleven["auto_generate_text"] is False and eleven["text"] == "t" * 100
    assert "language" in body_for(QWEN, "a voice that is warm", "t" * 100)
    assert audios_of(ELEVEN, {"previews": [{"audio": {"url": "u"}}, {"x": 1}]}) == ["u"]
    assert audios_of(QWEN, {"audio": {"url": "q"}}) == ["q"]
    assert audios_of(ELEVEN, {"previews": "no"}) == []


def test_each_preview_keeps_its_voice_id_and_the_saved_one() -> None:
    result = {
        "voice_id": "saved",
        "previews": [
            {"audio": {"url": "a"}, "generated_voice_id": "p1"},
            {"audio": {"url": "b"}},  # no id: ''
            {"audio": {"url": "c"}, "generated_voice_id": 7},  # not a string: ''
            {"generated_voice_id": "p4"},  # no audio: not a sample
        ],
    }
    assert previews_of(ELEVEN, result) == [("a", "p1"), ("b", ""), ("c", "")]
    assert saved_voice_of(result) == "saved" and saved_voice_of({"voice_id": 3}) == ""
    assert previews_of(QWEN, {"audio": {"url": "q"}}) == [("q", "")]


# --- the designer ---


def test_one_call_of_eleven_makes_the_samples(tmp_path: Path) -> None:
    made = studio(tmp_path)
    samples = made.design()
    assert [s.clip for s in samples] == [f"voices/sample0-{n}.mp3" for n in (1, 2, 3)]
    assert all(s.model == ELEVEN and s.seconds == 14.0 for s in samples)
    assert len(made.provider.submits) == 1  # one call, three samples
    assert [s.preview_id for s in samples] == ["preview-0", "preview-1", "preview-2"]
    assert {s.saved_voice_id for s in samples} == {"saved-1"}
    assert ELEVEN in made.provider.submits[0].url
    assert all(
        r.persona_id is None for r in made.ledger.reservations.values()
    )  # no persona, like every spawn call
    assert (made.folder / samples[0].clip).read_bytes() == b"mp3 sound"


def test_no_more_samples_than_the_limit(tmp_path: Path) -> None:
    made = studio(tmp_path, result=[previews(5)])
    assert len(made.design(limit=3)) == 3
    assert len(made.provider.submits) == 1  # three or more: no top-up


def test_fewer_than_three_gets_one_top_up_call(tmp_path: Path) -> None:
    made = studio(tmp_path, result=[previews(2), previews(2)])
    samples = made.design()
    assert [s.clip for s in samples] == [f"voices/sample0-{n}.mp3" for n in (1, 2, 3)]
    assert len(made.provider.submits) == 2  # the call, and one top-up
    assert all(ELEVEN in s.url for s in made.provider.submits)  # the same model
    state = json.loads((made.folder / "voice_design.json").read_text())
    assert state[f"voices0/{ELEVEN}/topup"]["status"] == "done"
    assert all((made.folder / s.clip).is_file() for s in samples)


def test_only_one_top_up_whatever_it_gives(tmp_path: Path) -> None:
    made = studio(tmp_path, result=[previews(1), previews(1)])
    assert len(made.design()) == 2  # one more call, never a third
    assert len(made.provider.submits) == 2


def test_a_top_up_that_fails_keeps_what_was_paid_for(tmp_path: Path) -> None:
    refs = fal_provider().submit[0]
    made = studio(tmp_path, submit=[refs, answer(422)], result=[previews(2)])
    assert len(made.design()) == 2
    assert len(made.provider.submits) == 2


def test_a_top_up_over_the_cap_is_not_sent(tmp_path: Path) -> None:
    capped = studio(
        tmp_path, cap="0.0350", result=[previews(2)]
    )  # one call's worst case
    assert len(capped.design()) == 2
    assert len(capped.provider.submits) == 1


def test_a_top_up_that_may_have_been_sent_is_never_sent_again(tmp_path: Path) -> None:
    refs = fal_provider().submit[0]
    made = studio(tmp_path, submit=[refs, answer(500)], result=[previews(2)])
    assert len(made.design()) == 2  # fal didn't say if it took the top-up
    again = studio(tmp_path, result=[previews(2)])
    assert len(again.design()) == 2 and again.provider.submits == []


def test_a_step_that_is_done_is_never_paid_twice(tmp_path: Path) -> None:
    made = studio(tmp_path)
    made.design()
    again = studio(tmp_path)
    assert len(again.design()) == 3 and again.provider.submits == []


def test_qwen_is_used_only_if_eleven_fails(tmp_path: Path) -> None:
    fine = studio(tmp_path / "a")
    fine.design()
    assert all(QWEN not in s.url for s in fine.provider.submits)
    refs = fal_provider().submit[0]
    failing = studio(
        tmp_path / "b", submit=[answer(422, {"detail": []}), refs], result=[QWEN_ANSWER]
    )
    samples = failing.design()
    assert [s.model for s in samples] == [QWEN, QWEN]  # one sample, and one top-up
    urls = [s.url for s in failing.provider.submits]
    assert ELEVEN in urls[0] and all(QWEN in u for u in urls[1:])
    assert len(urls) == 3


def test_nothing_is_made_when_both_fail(tmp_path: Path) -> None:
    both = studio(tmp_path, submit=[answer(422), answer(422)])
    with pytest.raises(Exception, match="HTTP 422"):
        both.design()


def test_a_job_that_may_have_been_sent_is_never_sent_again(tmp_path: Path) -> None:
    refs = fal_provider().submit[0]
    made = studio(
        tmp_path, submit=[answer(500), refs], result=[QWEN_ANSWER]
    )  # fal didn't say if it took eleven's job
    made.design()  # qwen made it; eleven stays "sending"
    state = json.loads((made.folder / "voice_design.json").read_text())
    assert state[f"voices0/{ELEVEN}"]["status"] == "sending"
    blocked = studio(tmp_path, submit=[answer(500)])
    with pytest.raises(MaybeSent, match="may have been sent"):
        asyncio.run(blocked.designer._job(ELEVEN, "p" * 30, "t" * 120, 0, 3, 1))
    assert blocked.provider.submits == []


def test_a_job_that_was_never_sent_can_be_sent_again(tmp_path: Path) -> None:
    refs = fal_provider().submit[0]
    made = studio(tmp_path, submit=[NotSent("no network"), NotSent("no network")])
    with pytest.raises(Exception, match="not sent"):
        made.design()
    state = json.loads((made.folder / "voice_design.json").read_text())
    assert all("status" not in entry for entry in state.values() if "call_id" in entry)
    again = studio(tmp_path, submit=[refs], result=[previews(3)])
    assert len(again.design()) == 3


def test_a_new_attempt_is_a_new_paid_call(tmp_path: Path) -> None:
    made = studio(tmp_path, result=[previews(3), previews(3)])
    made.design(attempt=0)
    refs = fal_provider().submit[0]
    again = Studio(
        tmp_path, fal_provider(submit=[refs], result=[previews(3)], files=[b"x"])
    )
    assert len(again.design(attempt=1)) == 3 and len(again.provider.submits) == 1


# --- the pipeline step ---


def lab_with_designer(folder: Path) -> tuple[Lab, "FakeVoiceDesigners"]:
    lab = Lab(folder)
    made = FakeVoiceDesigners(lab)
    lab.spawner.designer = made.for_run
    return lab, made


class FakeVoiceDesigners:
    def __init__(self, lab: Lab) -> None:
        self.lab = lab
        self.designers: dict[str, FakeVoiceDesigner] = {}

    def for_run(self, run_id: str) -> FakeVoiceDesigner:
        return self.designers.setdefault(
            run_id, FakeVoiceDesigner(self.lab.spawner.store.folder(run_id))
        )


def test_the_spawner_listens_and_picks_one(tmp_path: Path) -> None:
    lab, designers = lab_with_designer(tmp_path)
    made = run(lab.spawner.new(form()))
    run(lab.spawner.voices(made))
    assert [o.index for o in made.voice_options] == [1, 2, 3]
    [asked] = designers.designers[made.run_id].asked
    # the age and gender the person gave, then their own voice line
    # and always an accent: eleven-v3 picks one at random otherwise
    assert asked[0] == (
        "A 24-year-old woman. bright, quick, laughs at herself, slightly breathless. "
        "Speaks with a American English accent. " + PACE + " " + STEADY
    )
    # the line is written for this character, once, and kept in the run
    assert asked[1] == FAKE_VOICE_LINE == made.voice_text and made.voice is None
    assert (
        lab.config.voice.line_min_chars
        <= len(asked[1])
        <= lab.config.voice.line_max_chars
    )
    assert lab.llm.calls.count("SpawnVoiceLine") == 1
    run(lab.spawner.pick_voice(made, 2))
    assert made.voice_picked == 2 and made.voice is not None
    assert "sample 2" in made.voice.source
    clip = lab.store.assets(made.run_id) / made.persona.module.voice.clip  # type: ignore[operator]
    assert clip.read_bytes() == b"ID3 sample 2"
    saved = run(lab.store.load(made.run_id))
    assert saved.voice_picked == 2 and len(saved.voice_options) == 3
    # each preview's own id is kept with the run (to save the voice later)
    assert [o.preview_id for o in saved.voice_options] == [
        f"fake-preview-{n}" for n in (1, 2, 3)
    ]


def test_picking_a_sample_does_not_approve_a_voice(tmp_path: Path) -> None:
    lab, _ = lab_with_designer(tmp_path)
    made = run(lab.spawner.new(form()))
    run(lab.spawner.voices(made))
    run(lab.spawner.pick_voice(made, 1))
    assert not (lab.store.folder(made.run_id) / "approvals.json").exists()


def test_the_samples_are_made_once_and_a_voice_picked_is_kept(tmp_path: Path) -> None:
    lab, designers = lab_with_designer(tmp_path)
    made = run(lab.spawner.new(form()))
    with pytest.raises(StepError, match="no sample 1"):
        run(lab.spawner.pick_voice(made, 1))
    run(lab.spawner.voices(made))
    with pytest.raises(StepError, match="--again"):
        run(lab.spawner.voices(made))
    assert len(designers.designers[made.run_id].asked) == 1
    run(lab.spawner.voices(made, again=True))
    assert designers.designers[made.run_id].asked[-1][2] == 1  # a new attempt
    run(lab.spawner.pick_voice(made, 3))
    with pytest.raises(StepError, match="picked already"):
        run(lab.spawner.voices(made, again=True))


def test_the_voice_prompt_has_the_age_and_the_gender_of_any_kind(
    tmp_path: Path,
) -> None:
    lab, designers = lab_with_designer(tmp_path)
    made = run(lab.spawner.new(form(age=31, gender="non-binary", voice="dry and slow")))
    run(lab.spawner.voices(made))
    assert designers.designers[made.run_id].asked[0][0] == (
        "A 31-year-old non-binary person. dry and slow. "
        "Speaks with a American English accent. "
        + STEADY  # "slow" is asked for: no pace
    )


def test_a_prompt_too_short_for_the_model_gets_the_longer_description(
    tmp_path: Path,
) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    made.form = form(
        age=18, gender="m", voice="x"
    )  # "A 18-year-old m. x": 18 characters
    prompt = lab.spawner._voice_prompt(made)
    assert made.persona.module.voice.voice_description in prompt
    assert prompt.startswith("A 18-year-old m. x. ")
    assert prompt.endswith(
        "Speaks with a American English accent. " + PACE + " " + STEADY
    )


def test_a_backend_without_a_designer_says_so(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    with pytest.raises(StepError, match="can't design"):
        run(lab.spawner.voices(made))


def test_an_accent_the_person_named_is_not_overridden(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    for line in (
        "a soft Scottish accent, calm",
        "bright, with a Brazilian lilt",
        "slow, dry, southern drawl",
        "ACCENT: none really, just quick",
    ):
        made.form = form(voice=line)
        prompt = lab.spawner._voice_prompt(made)
        assert "American English" not in prompt and line in prompt
    for line in (
        "bright, quick, laughs at herself",
        "warm and unhurried, English teacher",
    ):
        made.form = form(voice=line)
        assert lab.spawner._voice_prompt(made).endswith(
            "Speaks with a American English accent. " + PACE + " " + STEADY
        )


def test_new_voices_say_the_same_line_and_a_phase_run_twice_pays_once(
    tmp_path: Path,
) -> None:
    lab, designers = lab_with_designer(tmp_path)
    made = run(lab.spawner.new(form()))
    run(lab.spawner.voices(made))
    first = made.voice_text
    run(lab.spawner.voices(made, again=True, attempt=4))  # the phase with number 4
    run(lab.spawner.voices(made, again=True, attempt=4))  # run again by Temporal
    asked = designers.designers[made.run_id].asked
    assert [a[2] for a in asked] == [0, 4, 4]  # the same attempt: the same job key
    assert {a[1] for a in asked} == {first}  # one line, written once
    assert lab.llm.calls.count("SpawnVoiceLine") == 1
    assert made.attempts["voices"] == 4 and made.voice_picked is None


def test_the_lines_adjectives_are_tone_and_only_an_explicit_slow_request_changes_the_pace(
    tmp_path: Path,
) -> None:
    """eleven-v3 made "Low, calm, slightly amused, unhurried" slow and sleepy: the prompt states
    a quick delivery, and those adjectives stay tone and timbre."""
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    made.form = form(voice="Low, calm, slightly amused, unhurried")
    prompt = lab.spawner._voice_prompt(made)
    assert prompt.startswith(
        "A 24-year-old woman. Low, calm, slightly amused, unhurried. "
    )
    assert prompt.endswith(
        "Speaks with a American English accent. " + PACE + " " + STEADY
    )
    assert "natural, moderate" in PACE and "never sleepy or monotone" in PACE
    assert "no laughing" in STEADY and "no hesitations" in STEADY
    for line in (
        "slow and sleepy, an old storyteller",
        "a quiet WHISPER, secretive",
        "slowly, with a lazy drawl",
        "hushed and tired",
        "flat monotone, deadpan",
    ):
        made.form = form(voice=line)
        prompt = lab.spawner._voice_prompt(made)
        assert PACE not in prompt and line in prompt, line
        assert (
            "Speaks with a" in prompt or "drawl" in line
        )  # the accent is its own rule
    # An accent named and a pace asked for are independent.
    made.form = form(voice="a slow Scottish accent")
    assert lab.spawner._voice_prompt(made).endswith("a slow Scottish accent. " + STEADY)


# --- the estimate ---


def test_the_estimate_lists_eleven_and_the_fallback_that_may_not_run() -> None:
    paid = Settings(llm_backend="fake", media_backend="fal")  # type: ignore[arg-type]
    lines = estimate("voices", None, load_spawn_config(), paid)
    assert [line.model for line in lines] == [
        f"fal/{ELEVEN}",
        f"fal/{ELEVEN}",
        f"fal/{QWEN}",
    ]
    assert [line.count for line in lines] == [1, 1, 2]
    # priced by the characters: the longest line the character can be given
    assert lines[0].each_usd == Decimal("0.035") and "only if" not in lines[0].what
    assert "top-up" in lines[1].what and "only if" in lines[1].what
    assert lines[2].each_usd == Decimal("0.0315") and "only if" in lines[2].what
    assert estimate("voices", None, load_spawn_config(), Settings()) == []  # fake


# --- the commands ---


def command(folder: Path, *argv: str, **changes: object) -> tuple[int, list[str]]:
    lines: list[str] = []
    code = run(
        run_command(
            Settings(
                spawn_dir=folder / "runs",
                media_dir=folder / "media",
                **changes,  # type: ignore[arg-type]
            ),
            parse_args(argv),
            lines.append,
            lambda prompt: "",
            lambda: True,
        )
    )
    return code, lines


def test_voices_without_a_cap_prints_the_estimate_and_sends_nothing(
    tmp_path: Path,
) -> None:
    form_file = tmp_path / "form.json"
    form_file.write_text(json.dumps(FORM))
    assert command(tmp_path, "new", str(form_file))[0] == 0
    code, lines = command(tmp_path, "--paid", "voices", media_backend="fal")
    text = "\n".join(lines)
    assert code == 2 and f"fal/{ELEVEN}: 1 call(s) x USD 0.0350" in text
    assert f"fal/{QWEN}: 2 call(s)" in text and "top-up" in text
    assert "estimated total: USD 0.1330" in text  # the worst case, every "only if"
    assert "--max-usd" in text
    state = run(RunStore(tmp_path / "runs").load(RunStore(tmp_path / "runs").latest()))
    assert state.voice_options == []  # nothing was sent


def test_the_commands_make_the_samples_and_pick_one(tmp_path: Path) -> None:
    form_file = tmp_path / "form.json"
    form_file.write_text(json.dumps(FORM))
    command(tmp_path, "new", str(form_file))
    code, lines = command(tmp_path, "voices")
    assert code == 0 and "made 3 samples" in lines[0]
    code, lines = command(tmp_path, "pick-voice", "2")
    assert code == 0 and "approve-voice" in lines[0]
    code, lines = command(tmp_path, "report")
    page = Path(lines[-1].removeprefix("wrote "))
    assert (
        "Voice samples" in page.read_text() and (page.parent / "voice2.mp3").is_file()
    )
