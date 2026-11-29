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

from pydantic import BaseModel, ConfigDict, Field, model_validator

from genai_social.agents.reasoning.ports import LLMTier

SERVICE_ROOT = Path(__file__).resolve().parents[3]
"""services/agents (this file is services/agents/src/genai_social/agents/llm_models.py)."""
DEFAULT_CONFIG_PATH = SERVICE_ROOT / "config" / "llm_models.toml"


class TierModels(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    frontier: str
    mid: str
    cheap: str


class ModelSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    model: str
    """LiteLLM model string, e.g. anthropic/claude-sonnet-5-5."""
    effort: Literal["low", "medium", "high"]
    max_output_tokens: int = Field(gt=0)
    """Includes thinking. Also what the budget reserves for output before a call."""


class LLMModelMap(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    profiles: dict[str, TierModels]
    models: dict[str, ModelSpec]

    @model_validator(mode="after")
    def _check_aliases(self) -> Self:
        used = {a for tiers in self.profiles.values() for a in dict(tiers).values()}
        if missing := sorted(used - self.models.keys()):
            raise ValueError(f"no [models.<alias>] section for: {', '.join(missing)}")
        return self

    def spec_for(self, profile: str, tier: LLMTier) -> ModelSpec:
        return self.models[self.model_for(profile, tier)]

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
