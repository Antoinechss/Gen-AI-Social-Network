"""A retry of a structured answer is a paid call, so it says why it was needed: the rule that
was broken, never the model's answer."""

import asyncio
import logging
from typing import Any

import pytest

from genai_social.agents.reasoning.llm_output import (
    OutputValidationError,
    validate_with_retries,
)
from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.intro import IntroPlan

INTRO = load_spawn_config().intro


def shots(*seconds: int) -> list[dict[str, Any]]:
    return [
        {"prompt": f"shot {n}", "says": "", "duration_s": s}
        for n, s in enumerate(seconds)
    ]


def run(answers: list[dict[str, Any]]) -> IntroPlan:
    queue = list(answers)

    async def complete(prompt: str) -> Any:
        return queue.pop(0)

    return asyncio.run(
        validate_with_retries(complete, "plan", IntroPlan, {"intro": INTRO})
    )


def test_a_retry_logs_the_broken_rule_and_not_the_answer(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_words = "words of a stranger"
    bad = {"setting": secret_words, "shots": shots(4, 4, 4, 4)}  # 16 s, not 15
    good = {"setting": "a street", "shots": shots(4, 4, 4, 3)}
    with caplog.at_level(
        logging.WARNING, logger="genai_social.agents.reasoning.llm_output"
    ):
        plan = run([bad, good])
    assert sum(s.duration_s for s in plan.shots) == INTRO.seconds
    [line] = [r.getMessage() for r in caplog.records]
    assert "IntroPlan was invalid on attempt 1 of 3; asking again" in line
    assert f"the shots last 16 s, they must last {INTRO.seconds}" in line
    assert secret_words not in line


def test_giving_up_is_logged_too(caplog: pytest.LogCaptureFixture) -> None:
    bad = {"setting": "x street", "shots": shots(4, 4, 4, 4)}
    with (
        caplog.at_level(
            logging.WARNING, logger="genai_social.agents.reasoning.llm_output"
        ),
        pytest.raises(OutputValidationError),
    ):
        run([bad, bad, bad])
    lines = [r.getMessage() for r in caplog.records]
    assert len(lines) == 3 and "giving up" in lines[-1] and "asking again" in lines[0]
