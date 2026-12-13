"""The spend gate: every paid call of a command is logged (model, count, estimated USD)
and refused above the cap, which is 0 unless the person sets it."""

import asyncio
import json
from decimal import Decimal
from pathlib import Path

import pytest

from genai_social.agents.reasoning.ports import BudgetExceeded
from genai_social.llm.gate import SpendCapExceeded, SpendGate
from genai_social.llm.metering import PaidCalls
from genai_social.llm.prices import Units, load_price_book
from genai_social.llm.tracing import Usage
from genai_social.settings import Settings
from genai_social.spawn.__main__ import parse_args, run_command
from tests.fakes import FakeLedger, FakePersonas, FakeTracer
from tests.spawn_helpers import FORM, run

VIDEO = "fal/kling/v4/reference-to-video"
UNITS = Units(audio_seconds=Decimal(15))  # 15 s at USD 0.157: USD 2.355


class Calls:
    def __init__(self, gate: SpendGate, daily_eur: int = 100) -> None:
        self.ledger = FakeLedger()
        self.sent = 0
        self.paid = PaidCalls(
            ledger=self.ledger,
            prices=load_price_book(),
            personas=FakePersonas(),
            tracer=FakeTracer(),
            daily_budget_eur=Decimal(daily_eur),
            weekly_media_budget_eur=Decimal(100),
            usd_to_eur=Decimal(1),
            gate=gate,
        )

    def call(self) -> str:
        async def send() -> str:
            self.sent += 1
            return "done"

        return asyncio.run(
            self.paid.run(
                category="video",
                persona_id=None,
                tier=None,
                step="Test",
                model=VIDEO,
                worst_case=UNITS,
                send=send,
                usage_of=lambda done: Usage(UNITS, None),
            )
        )


def test_the_default_cap_is_zero_so_nothing_paid_runs() -> None:
    calls = Calls(SpendGate())
    with pytest.raises(SpendCapExceeded, match="--max-usd"):
        calls.call()
    assert calls.sent == 0 and calls.ledger.reservations == {}  # not even reserved


def test_a_call_is_logged_with_model_count_and_estimate_and_the_cap_is_cumulative() -> (
    None
):
    lines: list[str] = []
    gate = SpendGate("3", out=lines.append)
    calls = Calls(gate)
    assert calls.call() == "done"
    assert lines == [
        f"paid call: {VIDEO} x1, estimated USD 2.3550 (run total USD 2.3550 of USD 3.0000)"
    ]
    with pytest.raises(SpendCapExceeded, match="over this run's cap of USD 3.0000"):
        calls.call()  # 2.355 + 2.355 is over 3
    assert calls.sent == 1 and len(calls.ledger.reservations) == 1
    assert lines[-1].startswith(f"REFUSED {VIDEO} x1")
    assert gate.total_usd == Decimal("2.355") and gate.calls == 1


def test_a_call_a_budget_stops_does_not_use_up_the_cap() -> None:
    gate = SpendGate("10", out=lambda line: None)
    calls = Calls(gate, daily_eur=1)  # the daily budget is under one video
    with pytest.raises(BudgetExceeded) as stopped:
        calls.call()
    assert not isinstance(stopped.value, SpendCapExceeded)
    assert gate.total_usd == 0 and gate.calls == 0 and calls.sent == 0


def test_a_negative_cap_is_refused() -> None:
    with pytest.raises(ValueError):
        SpendGate("-1")


# --- The commands ---


def settings(folder: Path, **changes: object) -> Settings:
    return Settings(
        spawn_dir=folder / "runs",
        media_dir=folder / "media",
        **changes,  # type: ignore[arg-type]
    )


def command(folder: Path, *argv: str, **changes: object) -> tuple[int, list[str]]:
    lines: list[str] = []
    code = run(
        run_command(
            settings(folder, **changes),
            parse_args(argv),
            lines.append,
            lambda prompt: "",
            lambda: True,
        )
    )
    return code, lines


def made_run(folder: Path) -> None:
    form = folder / "form.json"
    form.write_text(json.dumps(FORM))
    assert command(folder, "new", str(form))[0] == 0  # fake backends: nothing is paid


def test_a_paying_command_without_max_usd_prints_its_estimate_and_sends_nothing(
    tmp_path: Path,
) -> None:
    made_run(tmp_path)
    before = (tmp_path / "runs").rglob("state.json")
    saved = {p: p.read_text() for p in before}
    paid = {"llm_backend": "litellm", "media_backend": "fal"}
    code, lines = command(tmp_path, "--paid", "looks", **paid)
    text = "\n".join(lines)
    assert code == 2
    assert (
        "fal/blackforestlabs/flux-3/klein/base/text-to-image/lora: 3 call(s) x USD 0.0350 = USD 0.1050"
        in text
    )
    # Each look is checked (ADR 0040), and a failed one is drawn and checked once more.
    assert "check each look" in text and "only if a look fails: drawn once" in text
    assert "estimated total: USD" in text and "--max-usd" in text
    code, lines = command(tmp_path, "--paid", "angles", **paid)
    assert (
        code == 2
        and "fal/blackforestlabs/flux-3/klein/base/edit-image/lora: 3 call(s)"
        in "\n".join(lines)
    )
    code, lines = command(tmp_path, "--paid", "intro", **paid)
    text = "\n".join(lines)
    assert code == 2
    assert (
        "fal/kling/v4/reference-to-video: 1 call(s) x USD 2.3550 = USD 2.3550" in text
    )
    assert "fal/fal-ai/kling-video/create-voice: 1 call(s)" in text
    assert "claude-haiku-5-5: 1 call(s)" in text  # the plan of the shots
    code, lines = command(tmp_path, "--paid", "intro", "--silent", **paid)
    assert "create-voice" not in "\n".join(lines)
    code, lines = command(
        tmp_path, "--paid", "new", str(tmp_path / "form.json"), **paid
    )
    assert (
        code == 2
        and "Moderation" not in "\n".join(lines)
        and "claude-haiku-5-5: 1 call(s)" in "\n".join(lines)
    )
    assert {p: p.read_text() for p in (tmp_path / "runs").rglob("state.json")} == saved


def test_fake_backends_need_no_cap_and_a_paid_backend_needs_the_flag(
    tmp_path: Path,
) -> None:
    made_run(tmp_path)
    assert command(tmp_path, "looks")[0] == 0  # fake: nothing paid, nothing asked
    with pytest.raises(Exception, match="--paid"):
        command(tmp_path, "intro", llm_backend="litellm")


def test_the_bakeoff_prints_its_estimate_and_sends_nothing_without_max_usd(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from genai_social.bakeoff.__main__ import main

    assert main(["round1", "--paid"]) == 2
    out = capsys.readouterr().out
    assert "7 call(s), estimated total: USD 3.1224" in out
    assert "fal-ai/minimax/voice-design" in out and "--max-usd" in out
    assert main(["round1"]) == 2  # without --paid it only says it is paid
