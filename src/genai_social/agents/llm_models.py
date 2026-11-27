"""Resolve (persona.llm_profile, tier) to a LiteLLM model alias from config.

Config path: $GENAI_LLM_MODELS, else config/llm_models.toml (relative to the cwd).
"""

import os
import tomllib
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from genai_social.agents.reasoning.ports import LLMTier

DEFAULT_CONFIG_PATH = Path("config/llm_models.toml")


class TierModels(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    frontier: str
    mid: str
    cheap: str


class LLMModelMap(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    profiles: dict[str, TierModels]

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
