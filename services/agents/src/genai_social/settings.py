"""Runtime settings from the environment (prefix GENAI_) or a local .env file."""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from genai_social.agents.reasoning.ports import DEFAULT_TOPIC_SIMILARITY_THRESHOLD

LLMBackend = Literal["fake"]
"""Only the offline LLM exists so far; "litellm" joins when the client lands."""
MediaBackend = Literal["fake"]
EmbedderBackend = Literal["fake"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="GENAI_", env_file=".env", extra="ignore"
    )

    database_url: str = "postgresql+psycopg://genai:genai@localhost:5433/genai"
    """SQLAlchemy URL; psycopg 3 driver (async capable). Matches docker-compose.yml."""

    topic_similarity_threshold: float = DEFAULT_TOPIC_SIMILARITY_THRESHOLD
    """Cosine similarity at or above which a planned topic counts as already covered."""

    llm_backend: LLMBackend = "fake"
    """GENAI_LLM_BACKEND: "fake" answers every LLM call offline (genai_social.fakes)."""

    media_backend: MediaBackend = "fake"
    """GENAI_MEDIA_BACKEND: "fake" returns placeholder fake://media/ URIs."""

    embedder_backend: EmbedderBackend = "fake"
    """GENAI_EMBEDDER_BACKEND: "fake" is a deterministic bag-of-words embedding."""

    admin_token: SecretStr | None = None
    """GENAI_ADMIN_TOKEN: the single token of the admin review tool, which refuses
    to start without it."""

    schedules_enabled: bool = False
    """GENAI_SCHEDULES_ENABLED: when false, sync_schedules creates and updates every
    schedule paused, so nothing fires on its own (manual triggers still work)."""


@lru_cache
def get_settings() -> Settings:
    return Settings()
