"""Opt-in tests of the real providers: a smoke test, which costs well under EUR 0.05,
the model part of the fact check, about $0.007 per case, the media critique on saved
images, and real media (one image and one 5 s video), which needs FAL_KEY, ffmpeg and
confirmed prices, and is capped at EUR 0.99.

    GENAI_LIVE=1 uv run pytest -rf -s -m live

Reads keys from the environment or services/agents/.env, and traces every call to
Langfuse. Uses an in-memory budget, no database. GENAI_LIVE_BUDGET_EUR caps the whole
session, on top of each test's own budget: a call whose worst case doesn't fit what's
left is never sent.
"""

import asyncio
import os
from collections.abc import Awaitable, Callable
from decimal import Decimal

import pytest
from pydantic import BaseModel, Field

from genai_social.agents.llm_models import load_llm_model_map
from genai_social.agents.reasoning.added_prompt import identity_prompt
from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.drafting_steps import (
    check_with_model,
    inspect_media,
)
from genai_social.agents.reasoning.ports import (
    EMBEDDING_DIMENSIONS,
    BudgetExceeded,
    Embedder,
    LLMClient,
    LLMTier,
    MediaClient,
    TransientError,
    Vector,
)
from genai_social.agents.schemas.drafting import FactCheck, MediaInspection
from genai_social.agents.schemas.loop import GenerationSpec
from genai_social.agents.schemas.persona import Persona
from genai_social.container import (
    build_embedder,
    build_llm,
    build_media,
    build_storage,
    build_tracer,
)
from genai_social.llm.metering import PaidCalls
from genai_social.llm.prices import load_price_book
from genai_social.media.frames import FfmpegFrames
from genai_social.media.storage import LocalMediaStorage
from genai_social.settings import DEFAULT_ENV_FILE, BackendNotReady, Settings
from tests.cases import FactCheckCase, case_images, load_cases, load_media_cases
from tests.fakes import FakeLedger, FakePersonas
from tests.helpers import OTHER_CHARACTER, OTHER_KNOWLEDGE
from tests.media_fakes import FakeMediaJobs

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("GENAI_LIVE") != "1", reason="set GENAI_LIVE=1 (paid API calls)"
    ),
]

SPENT_EUR: list[Decimal] = []
"""By each test so far. Calls that weren't settled count at their worst case."""


def live_budget(test_budget_eur: Decimal) -> Decimal:
    """What a test may spend: its own budget, or what's left for the session."""
    total = os.environ.get("GENAI_LIVE_BUDGET_EUR")
    if not total:
        return test_budget_eur
    left = Decimal(total) - sum(SPENT_EUR, Decimal(0))
    if not left > 0:  # also refuses NaN
        pytest.fail("GENAI_LIVE_BUDGET_EUR is used up", pytrace=False)
    return min(test_budget_eur, left)


TIERS: tuple[LLMTier, ...] = ("frontier", "mid", "cheap")


class Greeting(BaseModel):
    text: str = Field(description="A greeting of at most five words.", min_length=1)


def run_live(
    main: Callable[[LLMClient, Embedder, MediaClient], Awaitable[None]],
    persona: Persona,
    budget_eur: Decimal,
    *,
    media: bool = False,
) -> FakeLedger:
    """Run `main` on the real providers, and return what it spent."""
    budget_eur = live_budget(budget_eur)
    settings = Settings(
        _env_file=DEFAULT_ENV_FILE,  # type: ignore[call-arg]
        llm_backend="litellm",
        embedder_backend="local",  # free: it makes no paid call
        media_backend="fal" if media else "fake",
        media_storage="local",  # so that the files are easy to look at
    )
    settings.check_credentials()
    ledger = FakeLedger()
    tracer = build_tracer(settings)
    calls = PaidCalls(
        ledger=ledger,
        prices=load_price_book(),
        personas=FakePersonas(persona),
        tracer=tracer,
        daily_budget_eur=budget_eur,
        weekly_media_budget_eur=budget_eur,
        usd_to_eur=settings.usd_to_eur,
    )

    async def start() -> None:
        await main(
            build_llm(settings, calls),
            build_embedder(settings),
            build_media(settings, calls, FakeMediaJobs(), build_storage(settings)),
        )

    problem: str | None = None
    try:
        asyncio.run(start())
    except Exception as exc:  # noqa: BLE001 - reported below, without a traceback
        # Our own errors are safe to show; anything else could quote a key.
        expected = isinstance(
            exc,
            (StepFailed, TransientError, BudgetExceeded, BackendNotReady),
        )
        problem = f"{type(exc).__name__}: {exc}" if expected else type(exc).__name__
    finally:
        SPENT_EUR.append(ledger.total * settings.usd_to_eur)
        tracer.shutdown()
    if problem:
        pytest.fail(problem, pytrace=False)
    # Every call was settled, and our prices match LiteLLM's.
    assert ledger.settlements.keys() == ledger.reservations.keys()
    assert not any(s.mismatch for s in ledger.settlements.values())
    return ledger


def test_one_call_per_tier_and_one_local_embedding() -> None:
    vectors: list[Vector] = []

    async def main(llm: LLMClient, embedder: Embedder, _: MediaClient) -> None:
        for tier in TIERS:
            greeting = await llm.generate(
                persona=OTHER_CHARACTER,
                step="LiveSmokeTest",
                tier=tier,
                system="You write very short greetings.",
                prompt="Say hello.",
                output_type=Greeting,
            )
            assert greeting.text
        vectors.extend(
            await embedder.embed(["hello"], persona_id=OTHER_CHARACTER.core.id)
        )

    ledger = run_live(main, OTHER_CHARACTER, Decimal("0.5"))
    assert [len(vector) for vector in vectors] == [EMBEDDING_DIMENSIONS]
    models = load_llm_model_map()
    reservations = list(ledger.reservations.values())
    assert [f"{r.provider}/{r.model}" for r in reservations][:3] == [
        models.spec_for(OTHER_CHARACTER.core.llm_profile, tier).model for tier in TIERS
    ]
    assert len(reservations) >= 3  # the embedding is local: no reservation
    assert 0 < ledger.total < Decimal("0.05")
    print(f"\nlive smoke test cost: USD {ledger.total:.6f}")


CASES = load_cases()


@pytest.mark.parametrize("case", CASES.values(), ids=CASES.keys())
def test_fact_check_model_part(case: FactCheckCase) -> None:
    """Without the code part, so this shows what the model catches on its own."""
    results: list[FactCheck] = []

    async def main(llm: LLMClient, _: Embedder, __: MediaClient) -> None:
        results.append(
            await check_with_model(llm, OTHER_KNOWLEDGE, case.draft, case.sources)
        )

    ledger = run_live(main, OTHER_KNOWLEDGE, Decimal("0.2"))
    [result] = results
    print(f"\ncost: USD {ledger.total:.6f}; issues: {list(result.issues)}")
    assert (not result.issues) == case.model_passes
    if case.model_rejects:
        rejected = [check.claim for check in result.claims if not check.supported]
        assert any(case.model_rejects in claim for claim in rejected)


MEDIA_CASES = load_media_cases()


@pytest.mark.parametrize("name", MEDIA_CASES)
def test_media_critique_rejects_saved_case(name: str) -> None:
    """Only looks at saved images: it makes no media."""
    case = MEDIA_CASES[name]
    results: list[MediaInspection] = []

    async def main(llm: LLMClient, _: Embedder, __: MediaClient) -> None:
        results.append(
            await inspect_media(llm, OTHER_CHARACTER, case.spec, case_images(name))
        )

    ledger = run_live(main, OTHER_CHARACTER, Decimal("0.1"))
    [result] = results
    print(f"\ncost: USD {ledger.total:.6f}; calls: {len(ledger.reservations)}")
    print(result.model_dump_json(indent=2))
    assert not result.critique.passed  # a blocking safety note
    assert set(case.must_fail) <= set(result.failed_checks)


CHARACTER = identity_prompt(OTHER_CHARACTER.module)
"""The paid client refuses a prompt that doesn't say who is fictional (ADR 0014)."""
MEDIA_SPECS = (
    GenerationSpec(
        media_type="image",
        prompt=f"An illustrated chef looking up at a comet. No text.\n{CHARACTER}",
        negative_prompt="logos, text",
    ),
    GenerationSpec(
        media_type="video",
        prompt=(
            "An illustrated chef watching a comet, with a slow camera move. "
            f"Audio: soft ambient music only, with no speech or voice-over.\n{CHARACTER}"
        ),
        negative_prompt="logos, text",
        duration_s=5,
        audio="ambient",
    ),
)


def test_real_media_one_image_and_one_video() -> None:
    """Saves both files in the media folder (.media) and keeps them, to look at."""
    folder = Settings(_env_file=DEFAULT_ENV_FILE).media_dir  # type: ignore[call-arg]
    problems: list[str] = []

    async def main(llm: LLMClient, _: Embedder, media: MediaClient) -> None:
        for spec in MEDIA_SPECS:
            uri = await media.generate(spec, persona=OTHER_CHARACTER, step="LiveMedia")
            path = LocalMediaStorage(folder).path(uri)
            print(f"\n{spec.media_type}: {path} ({uri})")
            if spec.media_type == "video":
                info = await FfmpegFrames().video_info(path)
                print(info)
                if min(info.width, info.height) != 720 or info.width > info.height:
                    problems.append("the video isn't vertical 720p")
                if abs(info.duration_s - 5) > 0.5:
                    problems.append("the video doesn't last 5 s")
                if not info.has_audio:
                    problems.append("the video has no sound")
            images = await media.preview(uri)
            print(f"images given to the critique: {len(images)}")
            inspection = await inspect_media(llm, OTHER_CHARACTER, spec, images)
            print(inspection.model_dump_json(indent=2))

    ledger = run_live(main, OTHER_CHARACTER, Decimal("0.99"), media=True)
    for call_id, reservation in ledger.reservations.items():
        settled = ledger.settlements[call_id]
        print(
            f"{reservation.step} {reservation.model}: USD {settled.cost_usd:.6f} "
            f"(ours {settled.computed_usd}, reported {settled.reported_usd})"
        )
    print(f"total: USD {ledger.total:.6f}")
    assert ledger.total < 1
    assert problems == []
