"""Runtime settings from the environment or services/api/.env (the environment wins).

Secrets are SecretStr: unwrap one only inside the expression that needs it.
"""

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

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

    media_storage: Literal["s3", "local"] = "s3"
    """Where generated media is. "s3": posts link to the public bucket, which
    services/agents fills with published posts' files. "local": this service serves
    them from `media_dir` (only for tests)."""

    media_public_url: str = "http://127.0.0.1:8333/genai-public"
    """With s3, where the public bucket is read, e.g. its CDN domain. The agents'
    GENAI_MEDIA_PUBLIC_URL: set both to the same. This service has no storage keys."""

    media_dir: Path = SERVICE_ROOT.parent / "agents" / ".media"
    """With local storage, the agents' GENAI_MEDIA_DIR. Only read."""

    thumbnail_dir: Path = SERVICE_ROOT / ".thumbnails"
    """With local storage, where we keep the still images we make from videos."""

    share_base_url: str = "https://share.example.com"
    """Start of share links."""

    rate_limits: bool = True

    moderation_backend: Literal["off", "remote"] = "off"
    """API_MODERATION_BACKEND: who judges human comments and usernames (ADR 0023).
    "off" publishes everything unjudged (development and tests); "remote" asks
    services/agents' moderation server (Claude Haiku with our written policy, through
    the cost ledger) and needs API_MODERATION_URL and API_MODERATION_TOKEN."""

    moderation_url: str | None = None
    """Where that server is, on the internal network, e.g. http://moderation:8001."""

    moderation_token: SecretStr | None = None
    """The server's bearer token (its GENAI_MODERATION_TOKEN). Never printed or logged."""

    moderation_timeout_s: float = Field(default=2.0, gt=0, le=10)
    """Past this, the judge counts as down and comments publish unjudged."""

    moderation_retry_minutes: int = Field(default=10, gt=0, le=24 * 60)
    """A blocked comment posted again within this long is blocked again without a new
    call, and counts once."""

    spawns_paused: bool = False
    """API_SPAWNS_PAUSED: the kill switch. While true, `POST /spawn/genials` answers
    `503 spawns_paused` before it judges or keeps anything. A setting for now: the
    agents' admin tool will own a flag in the database (docs/plans/spawn-wiring.md)."""

    spawns_per_day: int = Field(default=2, ge=1)
    """API_SPAWNS_PER_DAY: forms one person may send in 24 hours, blocked ones included
    (each is a paid judgement)."""

    spawn_link_ttl_s: int = Field(default=600, gt=0)
    """How long a link to a candidate's file works (ADR 0015's short-lived links)."""

    signup_mode: Literal["open", "invite"] = "open"
    """API_SIGNUP_MODE: `invite` asks for an invite code to create an account (the
    closed alpha). The admin tool makes the codes."""

    def check(self) -> None:
        """Raise InvalidConfiguration if the API can't run with these settings."""
        if self.moderation_backend == "remote" and not (
            self.moderation_url and self.moderation_token
        ):
            raise InvalidConfiguration(
                "API_MODERATION_BACKEND=remote needs API_MODERATION_URL and "
                "API_MODERATION_TOKEN"
            )
        url = urlsplit(self.media_public_url)
        if self.media_storage == "s3" and not (
            url.scheme in ("http", "https")
            and url.netloc
            and not (url.query or url.fragment or url.username or url.password)
        ):
            raise InvalidConfiguration(
                "API_MEDIA_PUBLIC_URL must be an http(s) address, without a query "
                "or a password"
            )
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
