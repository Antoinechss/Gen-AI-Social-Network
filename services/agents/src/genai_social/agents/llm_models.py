"""Resolve (persona.llm_profile, tier) to a model from config.

Profiles map each tier to an alias; `[models.<alias>]` says which LiteLLM model it is
and how it is called.

Config path: $GENAI_LLM_MODELS, else services/agents/config/llm_models.toml (resolved
from this file, so it works whatever the current directory is).
"""

import os
import tomllib
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator

from genai_social.agents.reasoning.ports import LLMTier

SERVICE_ROOT = Path(__file__).resolve().parents[3]
"""services/agents (this file is services/agents/src/genai_social/agents/llm_models.py)."""
DEFAULT_CONFIG_PATH = SERVICE_ROOT / "config" / "llm_models.toml"


Effort = Literal["low", "medium", "high"]


class TierModels(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    frontier: str
    mid: str
    cheap: str


class ModelSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    model: str
    """LiteLLM model string, e.g. anthropic/claude-sonnet-5-5."""
    effort: Effort
    max_output_tokens: int = Field(gt=0)
    """Includes thinking. Also what the budget reserves for output before a call."""


class LLMModelMap(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    profiles: dict[str, TierModels]
    models: dict[str, ModelSpec]
    step_max_output_tokens: dict[str, PositiveInt] = {}
    """Lower output caps for some steps. They never raise a model's own cap."""
    step_effort: dict[str, Effort] = {}
    """Steps that think more or less than their tier's model does."""

    @model_validator(mode="after")
    def _check_aliases(self) -> Self:
        used = {a for tiers in self.profiles.values() for a in dict(tiers).values()}
        if missing := sorted(used - self.models.keys()):
            raise ValueError(f"no [models.<alias>] section for: {', '.join(missing)}")
        return self

    def spec_for(
        self, profile: str, tier: LLMTier, step: str | None = None
    ) -> ModelSpec:
        spec = self.models[self.model_for(profile, tier)]
        cap = self.step_max_output_tokens.get(step or "", spec.max_output_tokens)
        return spec.model_copy(
            update={
                "max_output_tokens": min(cap, spec.max_output_tokens),
                "effort": self.step_effort.get(step or "", spec.effort),
            }
        )

    def model_for(self, profile: str, tier: LLMTier) -> str:
        try:
            tiers = self.profiles[profile]
        except KeyError:
            known = ", ".join(sorted(self.profiles)) or "none"
            raise ValueError(
                f"unknown llm_profile {profile!r} (known: {known})"
            ) from None
        model: str = getattr(tiers, tier)
        return model


def load_llm_model_map(path: Path | None = None) -> LLMModelMap:
    path = path or Path(os.environ.get("GENAI_LLM_MODELS", DEFAULT_CONFIG_PATH))
    with path.open("rb") as file:
        return LLMModelMap.model_validate(tomllib.load(file))
