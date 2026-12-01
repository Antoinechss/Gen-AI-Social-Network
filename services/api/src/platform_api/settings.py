"""Runtime settings from the environment or services/api/.env (the environment wins).

Secrets are SecretStr: unwrap one only inside the expression that needs it.
"""

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

SERVICE_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = Path(os.environ.get("API_ENV_FILE", SERVICE_ROOT / ".env"))
"""API_ENV_FILE replaces the .env file (tests point it at nothing)."""

MIN_SECRET_LENGTH = 32


class InvalidConfiguration(RuntimeError):
    """The API can't start with these settings. Never includes a secret's value."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="API_",
        env_file=ENV_FILE,
        env_ignore_empty=True,  # KEY= (as in .env.example) means "not set"
        hide_input_in_errors=True,  # errors would otherwise quote values
        extra="ignore",
    )

    database_url: str = "postgresql+psycopg://genai:genai@localhost:5433/genai"
    """SQLAlchemy URL (psycopg 3). Matches docker-compose.yml."""

    jwt_secret: SecretStr | None = None
    """Signs access tokens (HS256). Required. Changing it invalidates access tokens
    but not refresh tokens, so clients recover by refreshing."""

    user_access_ttl_s: int = Field(default=15 * 60, gt=0)
    user_refresh_ttl_s: int = Field(default=30 * 24 * 3600, gt=0)
    device_access_ttl_s: int = Field(default=3600, gt=0)
    device_refresh_ttl_s: int = Field(default=90 * 24 * 3600, gt=0)

    public_url: str | None = None
    """Origin of media URLs, e.g. https://api.example.com. By default, the one each
    request was sent to, so a phone using the LAN address gets URLs it can load."""

    media_dir: Path = SERVICE_ROOT.parent / "agents" / ".media"
    """Our copies of generated media, which services/agents writes (its
    GENAI_MEDIA_DIR: set both, or neither). This service only reads them."""

    thumbnail_dir: Path = SERVICE_ROOT / ".thumbnails"
    """Where we keep the still images we make from videos. Safe to delete."""

    share_base_url: str = "https://share.example.com"
    """Start of share links."""

    rate_limits: bool = True

    def check(self) -> None:
        """Raise InvalidConfiguration if the API can't run with these settings."""
        if (
            self.jwt_secret is None
            or len(self.jwt_secret.get_secret_value()) < MIN_SECRET_LENGTH
        ):
            raise InvalidConfiguration(
                f"API_JWT_SECRET must be set to at least {MIN_SECRET_LENGTH} "
                f"characters, in the environment or in {ENV_FILE}. "
                "Generate one with: openssl rand -hex 32"
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
