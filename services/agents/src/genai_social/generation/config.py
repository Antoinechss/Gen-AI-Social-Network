"""config/monitor.toml: how long a paid job is expected to take, and how alerts behave."""

import os
import tomllib
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from genai_social.agents.llm_models import SERVICE_ROOT

DEFAULT_PATH = SERVICE_ROOT / "config" / "monitor.toml"


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Expected(_Strict):
    image: float = Field(gt=0)
    video: float = Field(gt=0)
    voice: float = Field(gt=0)
    speech: float = Field(gt=0)
    music: float = Field(gt=0)
    default: float = Field(gt=0)

    def seconds(self, kind: str) -> float:
        return float(getattr(self, kind, self.default))


class AlertRules(_Strict):
    lookback_hours: float = Field(gt=0)
    max_per_sweep: int = Field(ge=1)
    every_s: float = Field(gt=0)
    digest_hour_utc: int = Field(ge=0, le=23)


class MonitorConfig(_Strict):
    expected_s: Expected
    alerts: AlertRules


def load_monitor_config(path: Path | None = None) -> MonitorConfig:
    path = path or Path(os.environ.get("GENAI_MONITOR_CONFIG", DEFAULT_PATH))
    with path.open("rb") as file:
        return MonitorConfig.model_validate(tomllib.load(file))


@lru_cache(maxsize=1)
def monitor_config() -> MonitorConfig:
    return load_monitor_config()
