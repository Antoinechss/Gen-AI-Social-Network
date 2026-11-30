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
from genai_social.agents.schemas.persona import Persona
from genai_social.agents.workflows.post_workflow import CHECKS_BEFORE_MEDIA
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

    def reordered(persona: Persona, **options: bool) -> list[pipeline.StepName]:
        names = original(persona, **options)
        names.remove("Reflect")
        names.insert(names.index("Plan") + 1, "Reflect")
        return names

    monkeypatch.setattr(pipeline, "step_names", reordered)
    with pytest.raises(NondeterminismError):
        replay(next(p for p in HISTORIES if p.stem.startswith("post_")))


def scheduled(path: Path) -> list[str]:
    """The activities a recorded run scheduled, in order."""
    history = WorkflowHistory.from_json(path.stem, path.read_text())
    return [
        event.activity_task_scheduled_event_attributes.activity_type.name
        for event in history.events
        if event.HasField("activity_task_scheduled_event_attributes")
    ]


def test_histories_cover_both_orders() -> None:
    """Runs from before the patch replay the old order, the others the new one."""
    orders = set()
    for path in (p for p in HISTORIES if p.stem.startswith("post_")):
        names = scheduled(path)
        generate = names.index("generate")
        if "critique" in names:
            assert names.index("critique") > generate
            assert CHECKS_BEFORE_MEDIA not in path.read_text()
            orders.add("old")
        else:
            assert names.index("text_critique") < generate
            assert names.index("media_critique") > generate
            if "fact_check" in names:
                assert names.index("fact_check") < names.index("write_spec")
                orders.add("new, with fact check")
            orders.add("new")
    assert orders == {"old", "new", "new, with fact check"}
