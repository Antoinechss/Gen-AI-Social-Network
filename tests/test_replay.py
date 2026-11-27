"""Replay recorded PostWorkflow histories against the current code.

Fails when a change would break in-flight workflows (non-determinism).
See CLAUDE.md, "Workflow determinism".
"""

import asyncio
from pathlib import Path

import pytest
from temporalio.client import WorkflowHistory
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.worker import Replayer
from temporalio.workflow import NondeterminismError

from genai_social.agents.reasoning import pipeline
from genai_social.agents.workflows.worker import WORKFLOWS

HISTORIES = sorted((Path(__file__).parent / "histories").glob("*.json"))


def replay(path: Path) -> None:
    history = WorkflowHistory.from_json(path.stem, path.read_text())
    replayer = Replayer(workflows=WORKFLOWS, data_converter=pydantic_data_converter)
    asyncio.run(replayer.replay_workflow(history))


def test_histories_exist() -> None:
    assert HISTORIES, (
        "no histories recorded; run: uv run python -m tests.record_histories"
    )


@pytest.mark.parametrize("path", HISTORIES, ids=lambda p: p.stem)
def test_replay_is_deterministic(path: Path) -> None:
    replay(path)


def test_replay_catches_step_order_change(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guard the guard: reordering steps without workflow.patched() must fail replay."""
    original = pipeline.step_names

    def reordered(persona: object) -> list[pipeline.StepName]:
        names = original(persona)  # type: ignore[arg-type]
        names.remove("Reflect")
        names.insert(names.index("Plan") + 1, "Reflect")
        return names

    monkeypatch.setattr(pipeline, "step_names", reordered)
    with pytest.raises(NondeterminismError):
        replay(next(p for p in HISTORIES if p.stem.startswith("post_")))
