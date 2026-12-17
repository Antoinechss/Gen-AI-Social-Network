"""The engine lab (tests/simulation/lab.py), on the canned model: no paid call."""

import asyncio
import json
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import SecretStr

from genai_social.agents.schemas.engagement import ReplyBatch
from genai_social.llm.budget import CostReservation, Settlement
from genai_social.llm.gate import SpendCapExceeded
from genai_social.llm.prices import Units
from tests.simulation import lab_scenario
from tests.simulation.lab import dry_run, load_persona
from tests.simulation.lab_llm import (
    LabGate,
    LabLedger,
    RecordingLLM,
    real_llm,
    suggested_cap,
)
from tests.simulation.lab_page import render
from tests.simulation.lab_run import LabSimulation
from tests.spawn_helpers import run as run_async

JUNO = load_persona("juno")
TWO_DAYS = lab_scenario.load("rules").first_days(2)


@pytest.fixture(scope="module")
def sim() -> LabSimulation:
    simulation = LabSimulation(JUNO, TWO_DAYS, llm=RecordingLLM())
    asyncio.run(simulation.run())
    return simulation


def test_a_photo_and_a_video_a_day_in_the_scenario_formats(sim: LabSimulation) -> None:
    assert not sim.failures
    made = [(p.day, p.format, p.outcome) for p in sim.posts_log]
    assert made == [
        (0, "photo", "approved"),
        (0, "video", "approved"),
        (1, "photo", "approved"),
        (1, "video", "approved"),
    ]
    formats = [p.post.request.plan.format for p in sim.posts_log if p.post]
    assert formats == ["image", "video", "image", "video"]


def test_a_nudge_is_taken_by_the_next_post(sim: LabSimulation) -> None:
    [nudged] = [p for p in sim.posts_log if p.nudges]
    assert (nudged.day, nudged.hour) == (1, 9)
    assert nudged.nudges == ["Juno signs up for the building's talent show"]


def test_the_page_shows_replies_posts_memory_and_the_watch_list(
    sim: LabSimulation,
) -> None:
    page = render(sim, ["header"])
    for part in (
        "# @juno_downstairs (Juno)",
        "## Watch list",
        "## Day 2",
        "@sam: “Remember your sister?",
        "→ “Thanks! (offline reply",
        "from the nudge: “Juno signs up",
        "### What entered memory",
        "reply_sent: Replied to a comment by maya",
        "### Story at the end of the day",
    ):
        assert part in page


def test_the_watch_list_finds_a_word_wherever_it_got(sim: LabSimulation) -> None:
    sim.days[1].canon.append(
        sim.days[1].canon[0].model_copy(update={"text": "Has a sister in Porto."})
    )
    try:
        page = render(sim, [])
    finally:
        sim.days[1].canon.pop()
    assert "day 2, canon: …Has a sister in Porto.…" in page


def test_a_dry_run_estimates_both_models_without_paying() -> None:
    result = run_async(dry_run([JUNO], TWO_DAYS.first_days(1)))
    assert result.usd > 0
    text = "\n".join(result.lines)
    assert "claude-sonnet-5-5" in text and "claude-haiku-5-5" in text
    assert f"--max-usd {suggested_cap(result.usd):.2f}" in text


def test_the_cap_refuses_a_call_before_it_is_sent() -> None:
    gate = LabGate(0)
    llm = real_llm([JUNO], SecretStr("not-a-key"), LabLedger(gate))
    with pytest.raises(SpendCapExceeded):
        run_async(
            llm.generate(
                persona=JUNO,
                step="DraftReplies",
                tier="cheap",
                system="s",
                prompt="p",
                output_type=ReplyBatch,
            )
        )
    assert gate.refused and gate.total_usd == 0


def test_the_cap_counts_what_was_spent_not_the_worst_case() -> None:
    gate = LabGate(Decimal(1))
    ledger = LabLedger(gate)
    call = uuid4()
    gate.admit("m", 1, Decimal("0.80"))
    reservation = CostReservation(
        call_id=call,
        ts=datetime(2026, 12, 17, tzinfo=UTC),
        category="llm",
        provider="anthropic",
        model="m",
        tier="cheap",
        persona_id=None,
        workflow_id=None,
        run_id=None,
        step="DraftReplies",
        worst_case_usd=Decimal("0.80"),
        langfuse_trace_id=None,
        limits=None,  # type: ignore[arg-type]
    )
    ledger.reservations[call] = reservation
    real = Settlement(
        units=Units(),
        cost_usd=Decimal("0.05"),
        computed_usd=None,
        reported_usd=None,
        price_date=None,
        mismatch=False,
    )
    run_async(ledger.settle(call, real))
    run_async(ledger.settle(call, real))  # once only
    assert gate.total_usd == Decimal("0.05")


def test_a_knowledge_genial_is_refused(tmp_path) -> None:  # type: ignore[no-untyped-def]
    data = JUNO.model_dump(mode="json")
    data["core"]["content_mode"] = "knowledge"
    data["knowledge"] = {"knowledge_sources": ["usda.gov"]}
    path = tmp_path / "knows.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="fake"):
        load_persona(str(path))


def test_a_scenario_needs_a_format_for_each_post(tmp_path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "bad.toml"
    path.write_text('days = 1\nformats = ["photo"]\n')
    with pytest.raises(ValueError, match="formats"):
        lab_scenario.load(str(path))
