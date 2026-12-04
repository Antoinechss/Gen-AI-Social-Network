"""What paid calls cost, from config/prices.toml (versioned: see its comments).

Config path: $GENAI_PRICES, else services/agents/config/prices.toml.
"""

import os
import tomllib
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from genai_social.agents.llm_models import SERVICE_ROOT

DEFAULT_PRICES_PATH = SERVICE_ROOT / "config" / "prices.toml"
MILLION = Decimal(1_000_000)
MISMATCH_THRESHOLD = Decimal("0.05")
"""Reported and computed costs further apart than this are flagged: one is wrong."""

Usd = Annotated[Decimal, Field(ge=0)]


class UnknownPrice(LookupError):
    """prices.toml can't price this call."""


@dataclass(frozen=True)
class Units:
    """What a call used. Output tokens include thinking."""

    tokens_in: int = 0
    tokens_out: int = 0
    seconds: Decimal = Decimal(0)
    """Of video without sound."""
    audio_seconds: Decimal = Decimal(0)
    """Of video with sound, which can have its own price."""
    images: int = 0
    requests: int = 0
    """For what's priced per request, such as creating a voice."""
    characters: int = 0
    """Of text spoken by a text-to-speech model; its price is per 1,000."""

    def as_json(self) -> dict[str, int | float]:
        """Only the units that were used."""
        return {
            name: float(value) if isinstance(value, Decimal) else value
            for name, value in asdict(self).items()
            if value
        }


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class LongPrompt(_Strict):
    over: int = Field(gt=0)
    tokens_in: Usd
    tokens_out: Usd


class Price(_Strict):
    provider: str
    model: str
    effective_from: date
    tokens_in: Usd | None = None
    tokens_out: Usd | None = None
    seconds: Usd | None = None
    audio_seconds: Usd | None = None
    images: Usd | None = None
    requests: Usd | None = None
    characters: Usd | None = None
    """USD per 1,000 characters."""
    long_prompt: LongPrompt | None = None

    def cost(self, units: Units) -> Decimal:
        """In USD. Raises UnknownPrice if a unit that was used has no price."""
        tokens_in, tokens_out = self.tokens_in, self.tokens_out
        if self.long_prompt and units.tokens_in > self.long_prompt.over:
            tokens_in = self.long_prompt.tokens_in
            tokens_out = self.long_prompt.tokens_out
        total = Decimal(0)
        for name, used, rate, per in (
            ("tokens_in", Decimal(units.tokens_in), tokens_in, MILLION),
            ("tokens_out", Decimal(units.tokens_out), tokens_out, MILLION),
            ("seconds", units.seconds, self.seconds, Decimal(1)),
            (
                "audio_seconds",
                units.audio_seconds,
                self.audio_seconds,
                Decimal(1),
            ),
            ("images", Decimal(units.images), self.images, Decimal(1)),
            ("requests", Decimal(units.requests), self.requests, Decimal(1)),
            ("characters", Decimal(units.characters), self.characters, Decimal(1000)),
        ):
            if not used:
                continue
            if rate is None:
                raise UnknownPrice(f"no {name} price for {self.provider}/{self.model}")
            total += used * rate / per
        return total


@dataclass(frozen=True)
class ComputedCost:
    usd: Decimal
    price_date: date
    """effective_from of the price used."""


def split_model(model: str) -> tuple[str, str]:
    """ "anthropic/claude-x" -> ("anthropic", "claude-x")."""
    provider, separator, name = model.partition("/")
    if not (provider and separator and name):
        raise ValueError(f"expected provider/model, got {model!r}")
    return provider, name


class PriceBook:
    def __init__(self, prices: Iterable[Price]) -> None:
        self._versions: dict[tuple[str, str], list[Price]] = {}
        for price in sorted(prices, key=lambda p: p.effective_from):
            versions = self._versions.setdefault((price.provider, price.model), [])
            if versions and versions[-1].effective_from == price.effective_from:
                raise ValueError(
                    f"two prices for {price.provider}/{price.model} "
                    f"from {price.effective_from}"
                )
            versions.append(price)

    def cost(self, model: str, units: Units, at: datetime) -> ComputedCost:
        """What `units` of provider/model cost on that date (UTC)."""
        day = at.astimezone(UTC).date()
        versions = self._versions.get(split_model(model), [])
        current = [price for price in versions if price.effective_from <= day]
        if not current:
            raise UnknownPrice(f"prices.toml has no price for {model} on {day}")
        price = current[-1]
        return ComputedCost(price.cost(units), price.effective_from)


def load_price_book(path: Path | None = None) -> PriceBook:
    path = path or Path(os.environ.get("GENAI_PRICES", DEFAULT_PRICES_PATH))
    with path.open("rb") as file:
        # Decimal, so 0.1 is exactly 0.1.
        data = tomllib.load(file, parse_float=Decimal)
    return PriceBook(Price.model_validate(entry) for entry in data["prices"])


def is_mismatch(computed: Decimal, reported: Decimal) -> bool:
    return abs(reported - computed) > MISMATCH_THRESHOLD * computed
