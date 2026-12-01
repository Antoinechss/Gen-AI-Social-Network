"""Runtime settings from the environment or services/agents/.env (the environment wins).

Our own settings have the GENAI_ prefix; provider keys use their standard names. Keys
are SecretStr, passed to each client explicitly and never exported to os.environ.
"""

import os
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from genai_social.agents.llm_models import SERVICE_ROOT
from genai_social.agents.reasoning.ports import DEFAULT_TOPIC_SIMILARITY_THRESHOLD

LLMBackend = Literal["fake", "litellm"]
MediaBackend = Literal["fake", "fal", "replicate"]
EmbedderBackend = Literal["fake", "openai"]

DEFAULT_ENV_FILE = SERVICE_ROOT / ".env"
ENV_FILE = Path(os.environ.get("GENAI_ENV_FILE", DEFAULT_ENV_FILE))
"""GENAI_ENV_FILE replaces the .env file (tests point it at nothing)."""


class BackendNotReady(RuntimeError):
    """A real backend is enabled, but something it needs is missing."""


class MissingCredentials(BackendNotReady):
    """A real backend is enabled but a key it needs isn't set."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="GENAI_",
        env_file=ENV_FILE,
        env_ignore_empty=True,  # KEY= (as in .env.example) means "not set"
        populate_by_name=True,
        hide_input_in_errors=True,  # errors would otherwise quote values, keys included
        extra="ignore",
    )

    database_url: str = "postgresql+psycopg://genai:genai@localhost:5433/genai"
    """SQLAlchemy URL; psycopg 3 driver (async capable). Matches docker-compose.yml."""

    topic_similarity_threshold: float = DEFAULT_TOPIC_SIMILARITY_THRESHOLD
    """Cosine similarity at or above which a planned topic counts as already covered."""

    llm_backend: LLMBackend = "fake"
    """GENAI_LLM_BACKEND: "fake" answers every LLM call offline (genai_social.fakes);
    "litellm" calls the models in config/llm_models.toml (paid)."""

    media_backend: MediaBackend = "fake"
    """GENAI_MEDIA_BACKEND: "fake" returns placeholder fake://media/ URIs; "fal" and
    "replicate" make real images and videos (paid) with the models in
    config/media.toml. They need the real LLM too: it checks what they make."""

    media_dir: Path = SERVICE_ROOT / ".media"
    """GENAI_MEDIA_DIR: where our copies of generated media are kept."""

    assets_dir: Path = SERVICE_ROOT
    """GENAI_ASSETS_DIR: the folder that contains assets/personas/<handle>/, with our
    copies of each persona's reference images and voice clip."""

    drive_key_file: Path | None = None
    """GENAI_DRIVE_KEY_FILE: the JSON key of the Google service account that reads the
    team's persona folder. Keep it outside the repo."""

    drive_folder_id: str | None = None
    """GENAI_DRIVE_FOLDER_ID: the Drive id of the folder that has one subfolder per
    persona (the end of its URL)."""

    embedder_backend: EmbedderBackend = "fake"
    """GENAI_EMBEDDER_BACKEND: "fake" is a deterministic bag-of-words embedding;
    "openai" is text-embedding-3-small (paid). Vectors from different backends aren't
    comparable, so don't switch on a database that already has memories."""

    daily_budget_eur: Decimal = Field(default=Decimal("1.5"), gt=0)
    """GENAI_DAILY_BUDGET_EUR: cap on all paid calls per UTC day, on top of each
    persona's own daily_budget_eur."""

    weekly_media_budget_eur: Decimal = Field(default=Decimal(5), gt=0)
    """GENAI_WEEKLY_MEDIA_BUDGET_EUR: cap on images and videos per week (from Monday,
    UTC). They count towards the daily budgets too."""

    usd_to_eur: Decimal = Field(default=Decimal(1), gt=0)
    """GENAI_USD_TO_EUR: converts provider prices (USD) for the budgets. The default
    counts $1 as EUR 1, which overestimates spend while the euro is worth more."""

    anthropic_api_key: SecretStr | None = Field(
        default=None, validation_alias="ANTHROPIC_API_KEY"
    )
    openai_api_key: SecretStr | None = Field(
        default=None, validation_alias="OPENAI_API_KEY"
    )
    fal_key: SecretStr | None = Field(default=None, validation_alias="FAL_KEY")
    replicate_api_token: SecretStr | None = Field(
        default=None, validation_alias="REPLICATE_API_TOKEN"
    )
    langfuse_public_key: SecretStr | None = Field(
        default=None, validation_alias="LANGFUSE_PUBLIC_KEY"
    )
    langfuse_secret_key: SecretStr | None = Field(
        default=None, validation_alias="LANGFUSE_SECRET_KEY"
    )
    langfuse_host: str = Field(
        default="https://cloud.langfuse.com", validation_alias="LANGFUSE_HOST"
    )
    """Langfuse Cloud region, e.g. https://us.cloud.langfuse.com (default: EU)."""

    langfuse_project_id: str | None = Field(
        default=None, validation_alias="LANGFUSE_PROJECT_ID"
    )
    """Not a secret: it's in the project's URLs. The Costs page needs it to link to
    traces, and only shows their ids without it."""

    admin_token: SecretStr | None = None
    """GENAI_ADMIN_TOKEN: the single token of the admin review tool, which refuses
    to start without it."""

    schedules_enabled: bool = False
    """GENAI_SCHEDULES_ENABLED: when false, sync_schedules creates and updates every
    persona's schedules paused, so agents don't act on their own (manual triggers still
    work). They can call paid models."""

    metrics_schedule_enabled: bool = True
    """GENAI_METRICS_SCHEDULE_ENABLED: the same for the platform-metrics schedule, which
    never calls a model. Independent of GENAI_SCHEDULES_ENABLED."""

    @property
    def has_paid_backend(self) -> bool:
        return (
            self.llm_backend == "litellm"
            or self.embedder_backend == "openai"
            or self.media_backend != "fake"
        )

    def check_credentials(self) -> None:
        """Raise MissingCredentials, naming every missing variable (never a value)."""
        if self.media_backend != "fake" and self.llm_backend == "fake":
            raise MissingCredentials(
                f"GENAI_MEDIA_BACKEND={self.media_backend} needs "
                "GENAI_LLM_BACKEND=litellm: a fake LLM can't check real media"
            )
        required: dict[str, SecretStr | None] = {}
        if self.llm_backend == "litellm":
            required["ANTHROPIC_API_KEY"] = self.anthropic_api_key
        if self.embedder_backend == "openai":
            required["OPENAI_API_KEY"] = self.openai_api_key
        if self.media_backend == "fal":
            required["FAL_KEY"] = self.fal_key
        if self.media_backend == "replicate":
            required["REPLICATE_API_TOKEN"] = self.replicate_api_token
        if self.has_paid_backend:  # every paid call is traced
            required["LANGFUSE_PUBLIC_KEY"] = self.langfuse_public_key
            required["LANGFUSE_SECRET_KEY"] = self.langfuse_secret_key
        missing = [
            name
            for name, value in required.items()
            if value is None or not value.get_secret_value().strip()
        ]
        if missing:
            raise MissingCredentials(
                f"missing {', '.join(missing)} (GENAI_LLM_BACKEND={self.llm_backend}, "
                f"GENAI_EMBEDDER_BACKEND={self.embedder_backend}, "
                f"GENAI_MEDIA_BACKEND={self.media_backend}): set them in the "
                f"environment or in {ENV_FILE}, or use the fake backends"
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
