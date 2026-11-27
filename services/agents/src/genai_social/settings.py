"""Runtime settings from the environment (prefix GENAI_) or a local .env file."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

from genai_social.agents.reasoning.ports import DEFAULT_TOPIC_SIMILARITY_THRESHOLD


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="GENAI_", env_file=".env", extra="ignore"
    )

    database_url: str = "postgresql+psycopg://genai:genai@localhost:5433/genai"
    """SQLAlchemy URL; psycopg 3 driver (async capable). Matches docker-compose.yml."""

    topic_similarity_threshold: float = DEFAULT_TOPIC_SIMILARITY_THRESHOLD
    """Cosine similarity at or above which a planned topic counts as already covered."""


@lru_cache
def get_settings() -> Settings:
    return Settings()
