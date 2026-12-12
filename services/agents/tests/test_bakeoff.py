"""Voice bake-off, round 1: the same lines for every model, blind labels, and a job that
may have been sent is never sent again (issue #266)."""

import asyncio
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from genai_social.bakeoff.page import write_page
from genai_social.bakeoff.plan import CHARACTERS, DESIGN_MODELS, LINES, TEXT, body_for
from genai_social.bakeoff.run import (
    Blocked,
    Round1,
    State,
    draw_labels,
    items,
    relabel,
)
from genai_social.llm.metering import PaidCalls
from genai_social.llm.prices import load_price_book
from genai_social.media.http import NoAnswer, NotSent
from tests.fakes import FakeLedger, FakePersonas, FakeTracer
from tests.media_fakes import KEY, FakeProvider, answer, fal_provider

NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)
"""After the voice models' prices (prices.toml, 2026-12-12)."""
ELEVEN = answer(200, {"previews": [{"audio": {"url": "https://v3.fal.media/a.mp3"}}]})
AUDIO = answer(
    200, {"audio": {"url": "https://v3.fal.media/b.mp3"}, "custom_voice_id": "vm1"}
)
RESULTS = [ELEVEN, AUDIO, ELEVEN, AUDIO, AUDIO, ELEVEN, AUDIO]
"""In the order of items(): each model answers in its own shape."""


def convert(source: Path, target: Path) -> float:
    target.write_bytes(b"mp3 " + source.read_bytes())
    return 11.0


class Lab:
    def __init__(self, folder: Path, provider: FakeProvider) -> None:
        self.folder = folder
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
        self.runner = Round1(
            folder, provider, SecretStr(KEY), self.calls, prices,
            convert=convert, poll_s=0.001, clock=lambda: NOW,
        )  # fmt: skip

    def run(self, only: set[str] | None = None) -> list[str]:
        return asyncio.run(self.runner.run(only))


def lab(folder: Path, **provider: Any) -> Lab:
    provider = {"result": list(RESULTS), "files": [b"sound"]} | provider
    return Lab(folder, fal_provider(**provider))


def test_every_model_gets_the_same_lines_and_its_own_request() -> None:
    for character in CHARACTERS:
        for model in character.models:
            body = body_for(model, character)
            assert TEXT in body.values()  # the same text for all
            assert character.description in body.values()
    assert body_for("eleven", CHARACTERS[0])["auto_generate_text"] is False
    assert len(LINES) == 2 and all(len(line) < 250 for line in LINES)
    # MiniMax only for Livia (USD 3 a voice), eleven-v3 and Qwen for all three.
    assert [i.key for i in items() if i.model == "minimax"] == ["livia/minimax"]
    assert sum(i.model != "minimax" for i in items()) == 6


def test_round_one_makes_seven_voices_blind_and_counts_what_they_cost(
    tmp_path: Path,
) -> None:
    made = lab(tmp_path)
    assert len(made.run()) == 7
    state = State(tmp_path)
    for character in CHARACTERS:
        labels = state.data["labels"][character.key]
        assert sorted(labels.values()) == list("ABC")[: len(character.models)]
        for model, label in labels.items():
            entry = state.item(f"{character.key}/{model}")
            assert (
                entry["audio"] == f"audio/{character.key}_{label}.mp3"
            )  # no model in it
            assert (tmp_path / entry["audio"]).read_bytes() == b"mp3 sound"
    assert all(r.persona_id is None for r in made.ledger.reservations.values())
    total = sum(Decimal(state.item(i.key)["cost_usd"]) for i in items())
    assert Decimal("3.1") < total < Decimal("3.2")  # USD 3 of it is MiniMax
    assert state.item("livia/minimax")["voice_id"] == "vm1"
    sent_to = [s.url for s in made.provider.submits]
    assert all(any(DESIGN_MODELS[m] in url for m in DESIGN_MODELS) for url in sent_to)


def test_a_second_run_sends_nothing(tmp_path: Path) -> None:
    made = lab(tmp_path)
    made.run()
    paid = len(made.provider.submits)
    assert made.run() == [] and len(made.provider.submits) == paid


def test_a_job_that_may_have_been_sent_is_never_sent_again(tmp_path: Path) -> None:
    made = lab(tmp_path, submit=[answer(500)])  # fal didn't say if it took it
    with pytest.raises(Exception, match="may have received"):
        made.run({"livia/minimax"})
    assert len(made.provider.submits) == 1
    again = lab(tmp_path, submit=[answer(500)])
    with pytest.raises(Blocked, match="may have been sent"):
        again.run({"livia/minimax"})
    assert again.provider.submits == []


def test_a_job_that_was_never_sent_can_be_sent_again(tmp_path: Path) -> None:
    made = lab(tmp_path, submit=[NotSent("no network")])
    with pytest.raises(Exception, match="not sent"):
        made.run({"lucas/eleven"})
    assert State(tmp_path).item("lucas/eleven").get("status") is None
    again = lab(tmp_path, result=[ELEVEN])
    assert again.run({"lucas/eleven"}) == ["lucas/eleven"]


def test_a_job_that_was_sent_is_continued_when_the_run_is_interrupted(
    tmp_path: Path,
) -> None:
    status = [answer(200, {"status": "IN_PROGRESS"}), NoAnswer("down")] * 3
    made = lab(tmp_path, status=status[:1] + [NoAnswer("down")])
    # The first poll answers, then the connection fails for good: the job is "sent".
    with pytest.raises(Exception):  # noqa: B017 - any end of the run
        asyncio.run(asyncio.wait_for(made.runner.run({"lucas/eleven"}), timeout=0.2))
    assert State(tmp_path).item("lucas/eleven")["status"] == "sent"
    resumed = lab(tmp_path, result=[ELEVEN])
    resumed.run({"lucas/eleven"})
    assert resumed.provider.submits == []  # continued, never sent again


def test_labels_are_drawn_once_and_kept(tmp_path: Path) -> None:
    made = lab(tmp_path)
    made.run({"lucas/eleven"})
    first = json.loads((tmp_path / "state.json").read_text())["labels"]
    lab(tmp_path, result=[AUDIO]).run({"marcus/qwen"})
    assert json.loads((tmp_path / "state.json").read_text())["labels"] == first
    assert draw_labels()["livia"].keys() == {"eleven", "qwen", "minimax"}


def test_the_page_is_blind_until_the_key(tmp_path: Path) -> None:
    lab(tmp_path).run()
    page = write_page(State(tmp_path), tmp_path / "page")
    html = page.read_text()
    listening, _, key = html.partition("<details>")
    for hidden in (
        *DESIGN_MODELS.values(),
        *DESIGN_MODELS,
        "eleven",
        "minimax",
        "qwen",
    ):
        assert hidden not in listening  # nothing says which model is which
    assert all(f"audio/{c.key}_A.mp3" in listening for c in CHARACTERS)
    assert all(m in key for m in DESIGN_MODELS.values())
    assert "Total" in key
    assert len(list((tmp_path / "page" / "audio").glob("*.mp3"))) == 7


def test_a_model_never_gets_the_same_letter_for_every_character() -> None:
    for _ in range(200):
        labels = draw_labels()
        for model in ("eleven", "qwen"):
            assert (
                len({labels[c.key][model] for c in CHARACTERS if model in c.models}) > 1
            )


def test_relabelling_renames_the_files_and_pays_nothing(tmp_path: Path) -> None:
    made = lab(tmp_path)
    made.run()
    state = State(tmp_path)
    before = {
        i.key: (tmp_path / state.item(i.key)["audio"]).read_bytes() for i in items()
    }
    submits = len(made.provider.submits)
    swapped = {
        c.key: {m: "ABC"[(n + 1) % len(c.models)] for n, m in enumerate(c.models)}
        for c in CHARACTERS
    }
    relabel(state, swapped)
    again = State(tmp_path)
    for i in items():
        entry = again.item(i.key)
        assert entry["label"] == swapped[i.character.key][i.model]
        assert (tmp_path / entry["audio"]).read_bytes() == before[i.key]
    assert len(list((tmp_path / "audio").glob("*.mp3"))) == 7
    assert len(made.provider.submits) == submits
