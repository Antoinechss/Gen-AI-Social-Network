"""The code part of the fact check, on every case, with an LLM that accepts anything."""

import asyncio

import pytest

from genai_social.agents.reasoning.context import PipelineContext, Rewind
from genai_social.agents.reasoning.drafting_steps import FactCheck as FactCheckStep
from genai_social.agents.schemas.drafting import FactCheck
from tests.cases import FactCheckCase, load_cases
from tests.helpers import FACELESS_KNOWLEDGE, fact_check, setup

CASES = load_cases()


def test_there_are_good_and_bad_cases() -> None:
    assert next(iter(CASES)) == "01_venus_solar_day"
    assert {case.model_passes for case in CASES.values()} == {True, False}
    for case in CASES.values():
        # Code may miss what the model catches, but never rejects a good post.
        assert not (case.model_passes and case.code_issues)
        assert not (case.model_passes and case.model_rejects)


@pytest.mark.parametrize("case", CASES.values(), ids=CASES.keys())
def test_code_part(case: FactCheckCase) -> None:
    fakes = setup(FACELESS_KNOWLEDGE, fact_check())
    step = FactCheckStep(fakes.deps)
    ctx = PipelineContext(
        persona=FACELESS_KNOWLEDGE, draft=case.draft, sources=case.sources
    )

    if not case.code_issues:
        assert asyncio.run(step.run(ctx)) == ctx
        assert fakes.llm.count(FactCheck) == 1
        return
    with pytest.raises(Rewind) as failed:
        asyncio.run(step.run(ctx))
    assert failed.value.to == "DraftText"
    assert failed.value.reason == f"fact check failed: {'; '.join(case.code_issues)}"
    assert fakes.llm.calls == []
