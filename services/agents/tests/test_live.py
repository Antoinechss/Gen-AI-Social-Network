"""Opt-in smoke test of the real providers. Costs well under EUR 0.05.

    GENAI_LIVE=1 uv run pytest -rf -s -m live

Reads keys from the environment or services/agents/.env, makes one small call per tier
and one embedding, and traces them to Langfuse. Uses an in-memory budget, no database.
"""

import asyncio
import os
from decimal import Decimal

import pytest
from pydantic import BaseModel, Field

from genai_social.agents.llm_models import load_llm_model_map
from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import (
    EMBEDDING_DIMENSIONS,
    BudgetExceeded,
    LLMTier,
    TransientError,
)
from genai_social.container import build_embedder, build_llm, build_tracer
from genai_social.llm.metering import PaidCalls
from genai_social.settings import DEFAULT_ENV_FILE, Settings
from tests.fakes import FakeLedger, FakePersonas
from tests.helpers import FACELESS

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("GENAI_LIVE") != "1", reason="set GENAI_LIVE=1 (paid API calls)"
    ),
]

TIERS: tuple[LLMTier, ...] = ("frontier", "mid", "cheap")


class Greeting(BaseModel):
    text: str = Field(description="A greeting of at most five words.", min_length=1)


def test_one_call_per_tier_and_one_embedding() -> None:
    settings = Settings(
        _env_file=DEFAULT_ENV_FILE,  # type: ignore[call-arg]
        llm_backend="litellm",
        embedder_backend="openai",
    )
    settings.check_credentials()
    ledger = FakeLedger()
    tracer = build_tracer(settings)
    calls = PaidCalls(
        ledger=ledger,
        personas=FakePersonas(FACELESS),
        tracer=tracer,
        daily_budget_eur=Decimal("0.5"),
        usd_to_eur=settings.usd_to_eur,
    )

    async def main() -> None:
        llm = build_llm(settings, calls)
        for tier in TIERS:
            greeting = await llm.generate(
                persona=FACELESS,
                step="LiveSmokeTest",
                tier=tier,
                system="You write very short greetings.",
                prompt="Say hello.",
                output_type=Greeting,
            )
            assert greeting.text
        embedder = build_embedder(settings, calls)
        [vector] = await embedder.embed(["hello"], persona_id=FACELESS.core.id)
        assert len(vector) == EMBEDDING_DIMENSIONS

    problem: str | None = None
    try:
        asyncio.run(main())
    except Exception as exc:  # noqa: BLE001 - reported below, without a traceback
        # Our own errors are safe to show; anything else could quote a key.
        expected = isinstance(exc, (StepFailed, TransientError, BudgetExceeded))
        problem = f"{type(exc).__name__}: {exc}" if expected else type(exc).__name__
    finally:
        tracer.shutdown()
    if problem:
        pytest.fail(problem, pytrace=False)

    models = load_llm_model_map()
    assert [r.model for r in ledger.requests.values()][:3] == [
        models.spec_for(FACELESS.core.llm_profile, tier).model for tier in TIERS
    ]
    assert len(ledger.amounts) >= 4
    assert 0 < ledger.total < Decimal("0.05")
    print(f"\nlive smoke test cost: EUR {ledger.total:.6f}")
