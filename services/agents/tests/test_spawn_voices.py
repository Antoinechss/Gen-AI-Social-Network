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

from genai_social.llm.metering import PaidCalls
from genai_social.llm.prices import load_price_book
from genai_social.media.config import load_media_config
from genai_social.media.http import NotSent
from genai_social.settings import Settings
from genai_social.spawn.__main__ import parse_args, run_command
from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.estimate import estimate
from genai_social.spawn.fakes import FakeVoiceDesigner
from genai_social.spawn.pipeline import StepError
from genai_social.spawn.run import RunStore
from genai_social.spawn.voices import (
    FalVoiceDesigner,
    MaybeSent,
    audios_of,
    body_for,
)
from tests.fakes import FakeLedger, FakePersonas, FakeTracer
from tests.media_fakes import KEY, FakeProvider, answer, fal_provider
from tests.spawn_helpers import FORM, Lab, form, run

NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)
MEDIA = load_media_config("fal").provider
ELEVEN = MEDIA.voice_design or ""
QWEN = MEDIA.voice_design_fallback or ""


def previews(count: int) -> Any:
    return answer(
        200,
        {
            "text": "x",
            "previews": [
                {"audio": {"url": f"https://v3.fal.media/{n}.mp3"}}
                for n in range(count)
            ],
        },
    )


QWEN_ANSWER = answer(200, {"audio": {"url": "https://v3.fal.media/q.mp3"}})


def convert(source: Path, target: Path) -> float:
    target.write_bytes(b"mp3 " + source.read_bytes())
    return 14.0


class Studio:
    def __init__(self, folder: Path, provider: FakeProvider) -> None:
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


def studio(folder: Path, **provider: Any) -> Studio:
    provider = {"result": [previews(3)], "files": [b"sound"]} | provider
    return Studio(folder, fal_provider(**provider))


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


# --- the designer ---


def test_one_call_of_eleven_makes_the_samples(tmp_path: Path) -> None:
    made = studio(tmp_path)
    samples = made.design()
    assert [s.clip for s in samples] == [f"voices/sample0-{n}.mp3" for n in (1, 2, 3)]
    assert all(s.model == ELEVEN and s.seconds == 14.0 for s in samples)
    assert len(made.provider.submits) == 1  # one call, three samples
    assert ELEVEN in made.provider.submits[0].url
    assert all(
        r.persona_id is None for r in made.ledger.reservations.values()
    )  # no persona, like every spawn call
    assert (made.folder / samples[0].clip).read_bytes() == b"mp3 sound"


def test_no_more_samples_than_the_limit(tmp_path: Path) -> None:
    made = studio(tmp_path, result=[previews(5)])
    assert len(made.design(limit=3)) == 3
    fewer = studio(tmp_path / "b", result=[previews(2)])
    assert len(fewer.design(limit=3)) == 2  # what fal gave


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
    assert [s.model for s in samples] == [QWEN] and len(samples) == 1
    urls = [s.url for s in failing.provider.submits]
    assert ELEVEN in urls[0] and QWEN in urls[1]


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
        asyncio.run(blocked.designer._job(ELEVEN, "p" * 30, "t" * 120, 0, 3))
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
            run_id, FakeVoiceDesigner(self.lab.store.folder(run_id))
        )


def test_the_spawner_listens_and_picks_one(tmp_path: Path) -> None:
    lab, designers = lab_with_designer(tmp_path)
    made = run(lab.spawner.new(form()))
    run(lab.spawner.voices(made))
    assert [o.index for o in made.voice_options] == [1, 2, 3]
    [asked] = designers.designers[made.run_id].asked
    assert asked[0] == "bright, quick, laughs at herself, slightly breathless"
    assert asked[1] == lab.config.voice.text and made.voice is None
    lab.spawner.pick_voice(made, 2)
    assert made.voice_picked == 2 and made.voice is not None
    assert "sample 2" in made.voice.source
    clip = lab.store.assets(made.run_id) / made.persona.module.voice.clip  # type: ignore[operator]
    assert clip.read_bytes() == b"ID3 sample 2"
    saved = lab.store.load(made.run_id)
    assert saved.voice_picked == 2 and len(saved.voice_options) == 3


def test_picking_a_sample_does_not_approve_a_voice(tmp_path: Path) -> None:
    lab, _ = lab_with_designer(tmp_path)
    made = run(lab.spawner.new(form()))
    run(lab.spawner.voices(made))
    lab.spawner.pick_voice(made, 1)
    assert not (lab.store.folder(made.run_id) / "approvals.json").exists()


def test_the_samples_are_made_once_and_a_voice_picked_is_kept(tmp_path: Path) -> None:
    lab, designers = lab_with_designer(tmp_path)
    made = run(lab.spawner.new(form()))
    with pytest.raises(StepError, match="no sample 1"):
        lab.spawner.pick_voice(made, 1)
    run(lab.spawner.voices(made))
    with pytest.raises(StepError, match="--again"):
        run(lab.spawner.voices(made))
    assert len(designers.designers[made.run_id].asked) == 1
    run(lab.spawner.voices(made, again=True))
    assert designers.designers[made.run_id].asked[-1][2] == 1  # a new attempt
    lab.spawner.pick_voice(made, 3)
    with pytest.raises(StepError, match="picked already"):
        run(lab.spawner.voices(made, again=True))


def test_a_short_voice_line_gets_the_longer_description(tmp_path: Path) -> None:
    lab, designers = lab_with_designer(tmp_path)
    made = run(lab.spawner.new(form(voice="warm and slow")))
    run(lab.spawner.voices(made))
    asked = designers.designers[made.run_id].asked[0][0]
    assert asked == made.persona.module.voice.voice_description and len(asked) >= 20


def test_a_backend_without_a_designer_says_so(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    with pytest.raises(StepError, match="can't design"):
        run(lab.spawner.voices(made))


# --- the estimate ---


def test_the_estimate_lists_eleven_and_the_fallback_that_may_not_run() -> None:
    paid = Settings(llm_backend="fake", media_backend="fal")  # type: ignore[arg-type]
    lines = estimate("voices", None, load_spawn_config(), paid)
    assert [line.model for line in lines] == [f"fal/{ELEVEN}", f"fal/{QWEN}"]
    assert lines[0].count == 1 and lines[0].each_usd == Decimal("0.0204")
    assert lines[1].each_usd == Decimal("0.01836") and "only if" in lines[1].what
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
    assert code == 2 and f"fal/{ELEVEN}: 1 call(s) x USD 0.0204" in text
    assert f"fal/{QWEN}: 1 call(s)" in text and "estimated total: USD 0.0388" in text
    assert "--max-usd" in text
    state = RunStore(tmp_path / "runs").load(RunStore(tmp_path / "runs").latest())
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
