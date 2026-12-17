"""The lab's two LLMs.

A dry run uses the canned one and records every call, to estimate what a real run would
cost. A real run uses the agents' own client, so every call goes through `PaidCalls` and a
spend gate (llm/gate.py), with a ledger in memory instead of the database's."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel, SecretStr

from genai_social.agents.llm_models import load_llm_model_map
from genai_social.agents.reasoning.ports import LLMTier, MediaImage
from genai_social.agents.schemas.persona import Persona
from genai_social.fakes.llm import CannedLLM
from genai_social.llm.budget import CostReservation, Settlement
from genai_social.llm.gate import SpendCapExceeded, SpendGate
from genai_social.llm.prices import PriceBook, Units, load_price_book
from genai_social.spawn.fakes import FakeSpawnLLM
from tests.fakes import FakeLedger, FakePersonas, FakeTracer
from tests.simulation.world import SimClock

CHARS_PER_TOKEN = 3.5
if TYPE_CHECKING:
    from genai_social.llm.client import LiteLLMClient

PROMPT_OVERHEAD_TOKENS = 1200
"""The output schema and what the provider adds."""
OUTPUT_TOKENS: dict[str, int] = {"frontier": 2000, "mid": 1200, "cheap": 500}
"""An assumption, thinking included: a real run prints what it really cost."""


@dataclass(frozen=True)
class Call:
    step: str
    tier: str
    profile: str
    chars: int


class RecordingLLM:
    """The canned LLM, remembering the size of every prompt."""

    def __init__(self) -> None:
        self.canned = CannedLLM()
        self.recorded: list[Call] = []

    @property
    def calls(self) -> list[tuple[type[BaseModel], LLMTier]]:
        return self.canned.calls

    async def generate[T: BaseModel](
        self,
        *,
        persona: Persona,
        step: str,
        tier: LLMTier,
        system: str,
        prompt: str,
        output_type: type[T],
        validation_context: Mapping[str, object] | None = None,
        images: Sequence[MediaImage] = (),
    ) -> T:
        self.recorded.append(
            Call(step, tier, persona.core.llm_profile, len(system) + len(prompt))
        )
        return await self.canned.generate(
            persona=persona,
            step=step,
            tier=tier,
            system=system,
            prompt=prompt,
            output_type=output_type,
            validation_context=validation_context,
            images=images,
        )

    async def generate_for[T: BaseModel](
        self,
        *,
        persona_id: UUID | None,
        profile: str,
        step: str,
        tier: LLMTier,
        system: str,
        prompt: str,
        output_type: type[T],
        validation_context: Mapping[str, object] | None = None,
        images: Sequence[MediaImage] = (),
    ) -> T:
        """A spawn's call: the character file written from a form."""
        self.recorded.append(Call(step, tier, profile, len(system) + len(prompt)))
        return await FakeSpawnLLM().generate_for(
            persona_id=persona_id,
            profile=profile,
            step=step,
            tier=tier,
            system=system,
            prompt=prompt,
            output_type=output_type,
            validation_context=validation_context,
            images=images,
        )


@dataclass(frozen=True)
class ModelEstimate:
    model: str
    calls: int
    usd: Decimal


def estimate(calls: Sequence[Call], clock: SimClock) -> list[ModelEstimate]:
    """What these calls would cost on the real models, per model."""
    models, prices = load_llm_model_map(), load_price_book()
    found: dict[str, tuple[int, Decimal]] = {}
    for call in calls:
        tier: LLMTier = call.tier  # type: ignore[assignment]
        spec = models.spec_for(call.profile, tier, call.step)
        units = Units(
            int(call.chars / CHARS_PER_TOKEN) + PROMPT_OVERHEAD_TOKENS,
            min(OUTPUT_TOKENS[call.tier], spec.max_output_tokens),
        )
        count, usd = found.get(spec.model, (0, Decimal(0)))
        found[spec.model] = (count + 1, usd + _cost(prices, spec.model, units, clock))
    return [ModelEstimate(m, n, usd) for m, (n, usd) in sorted(found.items())]


def _cost(prices: PriceBook, model: str, units: Units, clock: SimClock) -> Decimal:
    return prices.cost(model, units, clock()).usd


def suggested_cap(estimated_usd: Decimal) -> Decimal:
    """Twice the estimate (rewrites, retries, longer memory than the canned one), and
    at least room for a few worst-case calls, rounded up to a quarter."""
    wanted = max(estimated_usd * 2, estimated_usd + Decimal("0.50"))
    return (wanted * 4).to_integral_value(rounding="ROUND_CEILING") / 4


class LabGate(SpendGate):
    """A spend gate that remembers it refused: the run stops there."""

    refused = False

    def admit(self, model: str, count: int, estimate_usd: Decimal) -> None:
        try:
            super().admit(model, count, estimate_usd)
        except SpendCapExceeded:
            self.refused = True
            raise


class LabLedger(FakeLedger):
    """The ledger of a real run. It gives back to the gate what a call didn't use, so
    that --max-usd caps what is really spent, plus the calls in flight."""

    def __init__(self, gate: SpendGate) -> None:
        super().__init__()
        self.gate = gate

    async def settle(self, call_id, settlement: Settlement) -> None:  # type: ignore[no-untyped-def]
        first = call_id not in self.settlements
        await super().settle(call_id, settlement)
        reservation: CostReservation = self.reservations[call_id]
        unused = reservation.worst_case_usd - settlement.cost_usd
        if first and unused > 0:
            self.gate.refund(unused, count=0)


def real_llm(
    personas: Sequence[Persona], api_key: SecretStr, ledger: LabLedger
) -> "LiteLLMClient":
    """The agents' client. No budgets of their own here: the gate's cap is the limit."""
    from genai_social.llm.client import LiteLLMClient
    from genai_social.llm.metering import PaidCalls

    unlimited = Decimal(1_000_000)
    calls = PaidCalls(
        ledger=ledger,
        prices=load_price_book(),
        personas=FakePersonas(*personas),
        tracer=FakeTracer(),
        daily_budget_eur=unlimited,
        weekly_media_budget_eur=unlimited,
        persona_daily_budget_eur=unlimited,
        usd_to_eur=Decimal(1),
        gate=ledger.gate,
    )
    return LiteLLMClient(models=load_llm_model_map(), api_key=api_key, calls=calls)
