"""What prompt caching saves on a run (ADR 0059).

A dry run can't ask the provider, so it replays its calls against the cache's rules: the
system prompt is read from the cache when the same model saw the same one less than 5
minutes before (in simulated time, as the calls would happen on the server), written
otherwise, and not cached at all under the model's minimum. Token counts are estimated,
so the result is given for two ways of counting. A real run reads what was billed."""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from genai_social.agents.llm_models import load_llm_model_map
from genai_social.llm.prices import Units, load_price_book
from tests.simulation.lab_llm import OUTPUT_TOKENS, PROMPT_OVERHEAD_TOKENS, LabLedger

CACHE_S = 300
MINIMUM_TOKENS = 512
"""Sonnet 5.5's and Haiku 5.5's."""
CHARS_PER_TOKEN = (3.5, 4.2)
"""The lab's estimate, and a closer one for English."""


@dataclass(frozen=True)
class Prompted:
    tier: str
    profile: str
    step: str
    persona: str
    system: str
    prompt_chars: int
    at: datetime


@dataclass(frozen=True)
class Saving:
    chars_per_token: float
    system_tokens: int
    reads: int
    writes: int
    usd_without: Decimal
    usd_with: Decimal

    @property
    def share(self) -> float:
        if not self.usd_without:
            return 0.0
        return float((self.usd_without - self.usd_with) / self.usd_without)


def replay(calls: Sequence[Prompted], chars_per_token: float) -> Saving:
    models, prices = load_llm_model_map(), load_price_book()
    last: dict[tuple[str, str, str], datetime] = {}
    without = with_cache = Decimal(0)
    reads = writes = 0
    sizes = []
    for call in calls:
        spec = models.spec_for(call.profile, call.tier, call.step)  # type: ignore[arg-type]
        system = int(len(call.system) / chars_per_token)
        rest = int(call.prompt_chars / chars_per_token) + PROMPT_OVERHEAD_TOKENS
        out = min(OUTPUT_TOKENS[call.tier], spec.max_output_tokens)
        sizes.append(system)
        without += prices.cost(spec.model, Units(system + rest, out), call.at).usd
        key = (
            spec.model,
            call.persona,
            hashlib.sha256(call.system.encode()).hexdigest(),
        )
        if system < MINIMUM_TOKENS:
            units = Units(system + rest, out)
        elif key in last and (call.at - last[key]).total_seconds() <= CACHE_S:
            reads += 1
            units = Units(rest, out, cache_read=system)
        else:
            writes += 1
            units = Units(rest, out, cache_write=system)
        last[key] = call.at
        with_cache += prices.cost(spec.model, units, call.at).usd
    size = sorted(sizes)[len(sizes) // 2] if sizes else 0
    return Saving(chars_per_token, size, reads, writes, without, with_cache)


def lines(calls: Sequence[Prompted]) -> list[str]:
    out = []
    for per in CHARS_PER_TOKEN:
        saving = replay(calls, per)
        out.append(
            f"  if a token is {per} characters: system prompt about "
            f"{saving.system_tokens} tokens, {saving.reads} cache reads and "
            f"{saving.writes} writes of {len(calls)} engine calls, USD "
            f"{saving.usd_without:.3f} -> {saving.usd_with:.3f} ({saving.share:.1%} saved)"
        )
    return out


def billed(ledger: LabLedger) -> str:
    """What a real run's cache did, from its ledger."""
    read = written = 0
    saved = Decimal(0)
    prices = load_price_book()
    for call_id, settlement in ledger.settlements.items():
        units = settlement.units
        r, w = units.cache_read, units.cache_write
        if not (r or w):
            continue
        read, written = read + r, written + w
        reservation = ledger.reservations[call_id]
        plain = Units(units.tokens_in + r + w, units.tokens_out)
        model = f"{reservation.provider}/{reservation.model}"
        saved += prices.cost(model, plain, reservation.ts).usd - ledger.cost(call_id)
    return (
        f"prompt cache: {read:,} tokens read, {written:,} written; "
        f"USD {saved:.3f} saved (ADR 0059)"
    )
