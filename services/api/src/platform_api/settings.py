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
    GENAI_MEDIA_PUBLIC_URL: set both to the same. The public bucket needs no key; see `s3_*` for the private one."""

    s3_endpoint: str | None = None
    """API_S3_ENDPOINT, e.g. https://<account-id>.r2.cloudflarestorage.com: the storage
    API, to read a spawn's private candidate files (ADR 0041). Used only with both keys
    below (and the bucket). Without them, the files can't be shown and the spawn's links
    answer 404."""

    s3_region: str = "auto"
    """API_S3_REGION: "auto" for R2."""

    s3_private_bucket: str | None = None
    """API_S3_PRIVATE_BUCKET: the agents' GENAI_S3_PRIVATE_BUCKET."""

    s3_access_key_id: SecretStr | None = None
    s3_secret_access_key: SecretStr | None = None
    """API_S3_ACCESS_KEY_ID / API_S3_SECRET_ACCESS_KEY: a READ-ONLY key on that bucket,
    made for this service and no other. Never the agents' key."""

    s3_spawn_prefix: str = ""
    """API_S3_SPAWN_PREFIX: the start of the keys of a spawn's files in the bucket. Empty
    today: the agents keep every file under its own name. Set it (e.g. `spawn/`) when they
    move candidates under one, and a provider that can limit a key to it will."""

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

    vision_backend: Literal["off", "remote"] = "off"
    """API_VISION_BACKEND: "Express your vision" (ADR 0065). "remote" sends voice notes to
    the moderation server (API_MODERATION_URL and API_MODERATION_TOKEN), which transcribes
    them and suggests the form's fields: paid calls. "off" answers
    `503 vision_unavailable`."""

    vision_timeout_s: float = Field(default=45.0, gt=0, le=90)
    """API_VISION_TIMEOUT_S: how long a voice note may take."""

    moderation_timeout_s: float = Field(default=2.0, gt=0, le=10)
    """Past this, the judge counts as down and comments publish unjudged."""

    moderation_spawn_timeout_s: float = Field(default=10.0, gt=0, le=30)
    """API_MODERATION_SPAWN_TIMEOUT_S: the same, for a spawn form: longer than a comment,
    and judged once per genial. Past it the form isn't judged: 503 `moderation_unavailable`
    (it fails closed, ADR 0038)."""

    moderation_retry_minutes: int = Field(default=10, gt=0, le=24 * 60)
    """A blocked comment posted again within this long is blocked again without a new
    call, and counts once."""

    email_backend: Literal["fake", "resend"] = "fake"
    """API_EMAIL_BACKEND (ADR 0060): "fake" keeps emails in memory and sends nothing
    (development and tests); "resend" sends them through Resend and needs
    API_RESEND_API_KEY. On a server with "fake", no code ever arrives."""

    resend_api_key: SecretStr | None = None
    """API_RESEND_API_KEY. Never printed or logged."""

    email_from: str = "Genials <no-reply@genialsocial.app>"
    """API_EMAIL_FROM: the sender; its domain must be verified at Resend."""

    email_timeout_s: float = Field(default=5.0, gt=0, le=30)
    """API_EMAIL_TIMEOUT_S: past this, a send counts as failed."""

    require_confirmed_email: bool = True
    """API_REQUIRE_CONFIRMED_EMAIL: whether an account made after confirmation came must
    confirm its email to comment, nudge or spawn (`403 email_not_confirmed`). Off, nobody is
    refused (a deploy before the email domain works). Accounts that existed before are never
    refused, whatever this says."""

    email_daily_cap: int = Field(default=100, ge=1)
    """API_EMAIL_DAILY_CAP: emails sent in 24 hours, all kinds (Resend's free plan allows
    100 a day). Above it nothing is sent, and a request that asked for a code says
    `429 rate_limited`."""

    unconfirmed_ttl_hours: int = Field(default=48, ge=1)
    """API_UNCONFIRMED_TTL_HOURS: an account that must confirm and hasn't is erased after
    this long, its username freed. Accounts that existed before confirmation are never."""

    anonymous_usage_days: int = Field(default=90, ge=1)
    """API_ANONYMOUS_USAGE_DAYS: events and views of a device that has no account are
    deleted after this many days, once summed up into daily totals (ADR 0061). Those of an
    account stay as long as the account."""

    sweep_interval_s: int = Field(default=3600, ge=0)
    """API_SWEEP_INTERVAL_S: how often that, the old codes and the old anonymous events and
    views are swept; 0 turns it off."""

    popularity_enabled: bool = True
    """API_POPULARITY_ENABLED: score every visible genial each hour, a few minutes after the
    hour (ADR 0073). Off, the scores stop where they are."""

    apple_client_ids: str = ""
    """API_APPLE_CLIENT_IDS: what Apple's ID tokens must be made for, separated by commas:
    the app's bundle id, and `host.exp.Exponent` for Expo Go. Empty turns Sign in with
    Apple off (`method: oauth` is refused with a 422)."""

    email_log_fake: bool = False
    """API_EMAIL_LOG_FAKE: the fake sender logs whole emails, codes included, so a
    developer can read them. Only scripts/dev-up.sh turns it on; never on a server."""

    spawns_paused: bool = False
    """API_SPAWNS_PAUSED: a second kill switch, in the environment. While true,
    `POST /spawn/genials` answers `503 spawns_paused` before it judges or keeps anything,
    whatever the database says. The owner's switch is `platform.switches`, row `spawns`
    (the admin tool's Spawns page); this is the fallback that needs no database."""

    spawns_per_day: int = Field(default=2, ge=1)
    """API_SPAWNS_PER_DAY: forms one person may send in 24 hours, blocked ones included
    (each is a paid judgement)."""

    simulated_purchases: bool = False
    """API_SIMULATED_PURCHASES: whether people may start a plan or buy Sparks themselves
    (ADR 0044: simulated, nothing is charged). Off by default, and on the alpha: the team
    grants plans and Sparks from the admin tool, because a granted plan costs real money to
    post for. Off, `PUT /me/genials/{handle}/plan` and `POST /me/sparks/purchases` answer
    `403 purchases_disabled`, and `GET /me/sparks` says so. Spending Sparks stays allowed."""

    sharing_enabled: bool = False
    """API_SHARING_ENABLED: whether share links are made. Off by default, and on the alpha:
    a link needs a public address (API_SHARE_BASE_URL) that opens something, and there is none
    yet. Off, `POST /posts/{id}/share` and `POST /agents/{handle}/share` answer
    `403 sharing_disabled` (no link, nothing counted), and `GET /config` says so, so the app
    hides Share."""

    spawn_link_ttl_s: int = Field(default=600, gt=0)
    """How long a link to a candidate's file works (ADR 0015's short-lived links)."""

    @property
    def apple_audiences(self) -> tuple[str, ...]:
        return tuple(i.strip() for i in self.apple_client_ids.split(",") if i.strip())

    def check(self) -> None:
        """Raise InvalidConfiguration if the API can't run with these settings."""
        if self.vision_backend == "remote" and not (
            self.moderation_url and self.moderation_token
        ):
            raise InvalidConfiguration(
                "API_VISION_BACKEND=remote needs API_MODERATION_URL and "
                "API_MODERATION_TOKEN"
            )
        if self.moderation_backend == "remote" and not (
            self.moderation_url and self.moderation_token
        ):
            raise InvalidConfiguration(
                "API_MODERATION_BACKEND=remote needs API_MODERATION_URL and "
                "API_MODERATION_TOKEN"
            )
        if self.email_backend == "resend" and not self.resend_api_key:
            raise InvalidConfiguration(
                "API_EMAIL_BACKEND=resend needs API_RESEND_API_KEY"
            )
        if "@" not in self.email_from or len(self.email_from) > 200:
            raise InvalidConfiguration("API_EMAIL_FROM must be a sender address")
        keys = (self.s3_access_key_id, self.s3_secret_access_key)
        if any(keys) and not (
            all(keys) and self.s3_endpoint and self.s3_private_bucket
        ):
            raise InvalidConfiguration(
                "API_S3_ACCESS_KEY_ID and API_S3_SECRET_ACCESS_KEY need each other, "
                "API_S3_ENDPOINT and API_S3_PRIVATE_BUCKET"
            )
        if self.s3_endpoint and urlsplit(self.s3_endpoint).scheme not in (
            "http",
            "https",
        ):
            raise InvalidConfiguration("API_S3_ENDPOINT must be an http(s) address")
        if self.s3_spawn_prefix and not self.s3_spawn_prefix.endswith("/"):
            raise InvalidConfiguration("API_S3_SPAWN_PREFIX must end with a /")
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
