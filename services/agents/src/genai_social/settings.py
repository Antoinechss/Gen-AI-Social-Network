"""Runtime settings from the environment or services/agents/.env (the environment wins).

Our own settings have the GENAI_ prefix; provider keys use their standard names. Keys
are SecretStr, passed to each client explicitly and never exported to os.environ.
"""

import os
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from genai_social.agents.llm_models import SERVICE_ROOT
from genai_social.agents.reasoning.ports import DEFAULT_TOPIC_SIMILARITY_THRESHOLD

LLMBackend = Literal["fake", "litellm"]
MediaBackend = Literal["fake", "fal", "replicate"]
MediaStorageKind = Literal["s3", "local"]
EmbedderBackend = Literal["fake", "local"]

DEFAULT_ENV_FILE = SERVICE_ROOT / ".env"
ENV_FILE = Path(os.environ.get("GENAI_ENV_FILE", DEFAULT_ENV_FILE))
"""GENAI_ENV_FILE replaces the .env file (tests point it at nothing)."""


class BackendNotReady(RuntimeError):
    """A real backend is enabled, but something it needs is missing."""


class MissingCredentials(BackendNotReady):
    """A real backend is enabled but a key it needs isn't set."""


class InvalidSetting(ValueError):
    """A setting has a value that can't work. The message names the variable, never
    its value (it may hold a secret, such as the keys in a URL)."""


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

    media_storage: MediaStorageKind = "s3"
    """GENAI_MEDIA_STORAGE: where our copies of generated media are kept. "s3" is
    any S3-compatible object storage (Cloudflare R2, or the container in
    docker-compose.yml, which the S3 defaults below match). "local" keeps them in
    GENAI_MEDIA_DIR, and is only for tests."""

    s3_endpoint: str = "http://127.0.0.1:8333"
    """GENAI_S3_ENDPOINT, e.g. https://<account-id>.r2.cloudflarestorage.com."""

    s3_region: str = "auto"
    """GENAI_S3_REGION: "auto" for R2."""

    s3_access_key_id: SecretStr = SecretStr("genai")
    s3_secret_access_key: SecretStr = SecretStr("genai-local-secret")
    s3_private_bucket: str = "genai-private"
    """GENAI_S3_PRIVATE_BUCKET: every generated file. Never public."""

    s3_public_bucket: str = "genai-public"
    """GENAI_S3_PUBLIC_BUCKET: only published posts' files, which anyone can read."""

    media_public_url: str = "http://127.0.0.1:8333/genai-public"
    """GENAI_MEDIA_PUBLIC_URL: where the public bucket is read, e.g. its CDN domain.
    The API's API_MEDIA_PUBLIC_URL: set both to the same."""

    cloudflare_zone_id: str | None = None
    """GENAI_CLOUDFLARE_ZONE_ID: the zone of the public bucket's domain. With the
    token, removed files are purged from the CDN."""

    cloudflare_api_token: SecretStr | None = None
    """GENAI_CLOUDFLARE_API_TOKEN: only needs "Cache Purge" on that zone."""

    media_cache_dir: Path = SERVICE_ROOT / ".media-cache"
    """GENAI_MEDIA_CACHE_DIR: with s3, downloaded copies of the files in use."""

    media_dir: Path = SERVICE_ROOT / ".media"
    """GENAI_MEDIA_DIR: the folder of the "local" storage, and of the media made
    before object storage, which `python -m genai_social.media migrate` uploads."""

    inactivity_days: int = Field(default=3, ge=1, le=365)
    """GENAI_INACTIVITY_DAYS: the admin's Genials page flags a genial that has published
    nothing for this many days. It only flags: nothing is paused for it."""

    spawn_dir: Path = SERVICE_ROOT / ".spawn"
    """GENAI_SPAWN_DIR: where `uv run spawn` keeps its runs (docs/runbooks/spawn.md)."""

    assets_dir: Path = SERVICE_ROOT
    """GENAI_ASSETS_DIR: the folder that contains assets/personas/<handle>/, with our
    copies of each persona's reference images and voice clip."""

    drive_key_file: Path | None = None
    """GENAI_DRIVE_KEY_FILE: the JSON key of the Google service account that reads the
    team's persona folder. Keep it outside the repo."""

    drive_folder_id: str | None = None
    """GENAI_DRIVE_FOLDER_ID: the Drive id of the folder that has one subfolder per
    persona (the end of its URL)."""

    embedder_backend: EmbedderBackend = "local"
    """GENAI_EMBEDDER_BACKEND: "local" is BAAI/bge-small-en-v1.5 on the CPU through
    fastembed (free, bundled in the image); "fake" is a deterministic bag-of-words
    embedding, for tests. Vectors from different backends aren't comparable, so don't
    switch on a database that already has memories."""

    embedder_cache_dir: Path | None = None
    """GENAI_EMBEDDER_CACHE_DIR: where the local embedder keeps its model. The image
    sets it to the folder it bundles the model in; without it, fastembed's default."""

    langfuse_log_content: bool = False
    """GENAI_LANGFUSE_LOG_CONTENT: also send to Langfuse the prompts and answers of the
    steps in llm.tracing.CONTENT_STEPS, none of which is given a person's comment
    (ADR 0025). Off unless set; the alpha compose turns it on."""

    daily_budget_eur: Decimal = Field(default=Decimal(15), gt=0)
    """GENAI_DAILY_BUDGET_EUR: cap on all paid calls per UTC day, on top of each
    persona's own cap."""

    persona_daily_budget_eur: Decimal = Field(default=Decimal(6), gt=0)
    """GENAI_PERSONA_DAILY_BUDGET_EUR: each persona's cap per UTC day, instead of the
    daily_budget_eur in its JSON (ADR 0028)."""

    style_lora_url: SecretStr | None = None
    """GENAI_STYLE_LORA_URL: the trained style LoRA's weights URL (https), on fal's CDN. That
    CDN is public by default and this repository is public: the URL is never in a file, a
    test or an ADR, only here, and is never printed."""
    spawn_daily_usd: Decimal = Field(default=Decimal(30), gt=0)
    """GENAI_SPAWN_DAILY_USD: the spawn pool's daily limit in USD (docs/plans/spawn-wiring.md):
    every call made for spawning a genial counts here, and never in the agents' budgets."""
    ntfy_topic: SecretStr | None = None
    """GENAI_NTFY_TOPIC: the ntfy.sh topic the alerts are sent to (docs/decisions/0049). Anyone who
    knows it can read and send to it: make it long and random, set it by hand, never write it in a
    file, a test or a log. Without it nothing is sent."""
    ntfy_server: str = "https://ntfy.sh"
    """GENAI_NTFY_SERVER: another ntfy server, if one day we run our own (https)."""
    admin_url: str | None = None
    """GENAI_ADMIN_URL: where the admin tool is for the person reading an alert (only reachable
    over Tailscale), e.g. http://100.x.y.z:8400. Without it an alert names the page only."""
    alerts_digest: Literal["off", "daily"] = "off"
    """GENAI_ALERTS_DIGEST: `daily` sends one summary each morning (UTC) besides the alerts."""
    alerts_review: bool = True
    """GENAI_ALERTS_REVIEW: an alert when a post or an intro enters the review queue (`false`: none)."""
    alerts_review_url: str | None = None
    """GENAI_ALERTS_REVIEW_URL: the admin's review page, opened from a review alert (over
    Tailscale). Never in a file in git (this repository is public). Without it: no link."""

    spawn_hold_usd: Decimal = Field(default=Decimal("3.10"), gt=0)
    """GENAI_SPAWN_HOLD_USD: what is kept in the pool when a spawn's look and voice are picked
    (the worst case of what is left to make: the intro's music track, USD 0.15, is included,
    ADR 0046), so that the spawner never fails on a cap."""
    spawn_remake_usd: Decimal = Field(default=Decimal("2.5"), ge=0)
    """GENAI_SPAWN_REMAKE_USD: what a rejected intro's free remake adds to the spawn's cap and
    keeps in the pool (the owner's decision of 2026-12-12): the hard total per spawn is
    the cap plus this."""
    spawn_max_running: int = Field(default=3, ge=1)
    """GENAI_SPAWN_MAX_RUNNING: spawns whose phase runs at the same time, overall."""
    spawn_voice: Literal["elevenlabs", "kling"] = "elevenlabs"
    """GENAI_SPAWN_VOICE: what a new spawned genial's voice is made from. `elevenlabs`: three
    designed samples (ADR 0036). `kling`: a video of it speaking, made once its look is picked
    (ADR 0051), for an app that has that screen. A spawn keeps the kind it started with."""
    spawn_cap_usd: Decimal = Field(default=Decimal("9.5"), gt=0)
    """GENAI_SPAWN_CAP_USD: the most one spawn may cost in USD, all its calls together."""
    spawned_monthly_eur: Decimal = Field(default=Decimal("0.50"), ge=0)
    """GENAI_SPAWNED_MONTHLY_EUR: what a spawned genial's daily life (replies, reflection)
    may cost in a calendar month, in EUR (ADR 0043). Its posts are paid by its entitlements."""
    story_mode: Literal["improvised", "seasons"] = "improvised"
    """GENAI_STORY_MODE: `improvised` plans each post from a brief rebuilt after every post
    (ADR 0077); `seasons` is the pre-written season of ADR 0063, until it is removed."""
    nudge_mode: Literal["always", "soft"] = "always"
    """GENAI_NUDGE_MODE: `always` makes the next post follow the owner's oldest unused
    nudge; `soft` offers it to the plan as an idea (ADR 0050)."""
    likes_choose_topics: bool = False
    """GENAI_LIKES_CHOOSE_TOPICS: off (the default), likes and views never steer what a genial
    posts next: its plan sees none of them (ADR 0055)."""
    idea_small_audience: int = Field(default=20, ge=0)
    """GENAI_IDEA_SMALL_AUDIENCE: while fewer people than this commented in the last 7
    days, one person's idea can become a post (ADR 0050)."""
    idea_crowd_people: int = Field(default=3, ge=1)
    """GENAI_IDEA_CROWD_PEOPLE: how many people an idea needs once the audience isn't small."""
    idea_every: int = Field(default=8, ge=1)
    """GENAI_IDEA_EVERY: at most 1 post in this many comes from comments."""
    weekly_media_budget_eur: Decimal = Field(default=Decimal(45), gt=0)
    """GENAI_WEEKLY_MEDIA_BUDGET_EUR: cap on images and videos per week (from Monday,
    UTC). They count towards the daily budgets too."""

    usd_to_eur: Decimal = Field(default=Decimal(1), gt=0)
    """GENAI_USD_TO_EUR: converts provider prices (USD) for the budgets; 0.86 is the
    expected value. The default counts $1 as EUR 1, which overestimates spend while
    the euro is worth more."""

    anthropic_api_key: SecretStr | None = Field(
        default=None, validation_alias="ANTHROPIC_API_KEY"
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

    moderation_token: SecretStr | None = None
    """GENAI_MODERATION_TOKEN: the secret services/api sends to the moderation server
    (`python -m genai_social.moderation`), which refuses to start without it."""

    moderation_daily_calls: int = Field(default=2000, gt=0)
    """GENAI_MODERATION_DAILY_CALLS: the most moderation calls a day (UTC), whoever
    types: past it, texts publish unjudged and are judged later. Haiku on a short text
    costs a fraction of a cent, so this bounds a day's moderation at a few euros."""

    vision_daily_calls: int = Field(default=50, gt=0)
    """GENAI_VISION_DAILY_CALLS: the most voice notes transcribed a day (UTC), whoever sends
    them (ADR 0065). Past it, the feature answers that it isn't available."""

    admin_token: SecretStr | None = None
    """GENAI_ADMIN_TOKEN: the single token of the admin review tool, which refuses
    to start without it."""

    admin_name: str = "admin"
    """GENAI_ADMIN_NAME: who the moderation log says decided. There is one admin
    token, so the tool can't tell two people apart."""

    music_enabled: bool = False
    """GENAI_MUSIC_ENABLED: put music under every video (ADR 0046). Off until the owner turns it on
    (the alpha): each new track is a paid call (USD 0.15), and it needs GENAI_MEDIA_BACKEND=fal."""
    music_source: Literal["bank", "generated"] = "bank"
    """GENAI_MUSIC_SOURCE: where the music comes from (ADR 0057). `bank`: the owner's real tracks
    (python -m genai_social.music import), and while the bank is empty the generated ones;
    `generated`: only the music model's (ADR 0046). Only matters with GENAI_MUSIC_ENABLED."""
    video_encode_enabled: bool = True
    """GENAI_VIDEO_ENCODE: encode every video once for phones, as the last step after the music
    (ADR 0057; H.264 720p, about 1.4 Mbps instead of 6 to 9). Free and local. Only with real media."""
    schedules_enabled: bool = False
    """GENAI_SCHEDULES_ENABLED: when false, sync_schedules creates and updates every
    persona's schedules paused, so agents don't act on their own (manual triggers still
    work). They can call paid models."""

    metrics_schedule_enabled: bool = True
    """GENAI_METRICS_SCHEDULE_ENABLED: the same for the platform-metrics schedule, which
    never calls a model. Independent of GENAI_SCHEDULES_ENABLED."""

    temporal_address: str = Field(
        default="localhost:7233", validation_alias="TEMPORAL_ADDRESS"
    )
    """The Temporal variables have no GENAI_ prefix: they're the ones Temporal's own
    tools use."""

    temporal_namespace: str = Field(
        default="default", validation_alias="TEMPORAL_NAMESPACE"
    )
    temporal_tls: bool = Field(default=False, validation_alias="TEMPORAL_TLS")
    """TEMPORAL_TLS: true for Temporal Cloud. Implied by an API key or a certificate."""

    temporal_api_key: SecretStr | None = Field(
        default=None, validation_alias="TEMPORAL_API_KEY"
    )
    temporal_tls_client_cert_path: Path | None = Field(
        default=None, validation_alias="TEMPORAL_TLS_CLIENT_CERT_PATH"
    )
    """With the key path, for mutual TLS (instead of an API key)."""

    temporal_tls_client_key_path: Path | None = Field(
        default=None, validation_alias="TEMPORAL_TLS_CLIENT_KEY_PATH"
    )
    temporal_tls_server_ca_cert_path: Path | None = Field(
        default=None, validation_alias="TEMPORAL_TLS_SERVER_CA_CERT_PATH"
    )
    """Only for a server whose certificate isn't signed by a public authority."""

    temporal_tls_server_name: str | None = Field(
        default=None, validation_alias="TEMPORAL_TLS_SERVER_NAME"
    )

    personas_from_release: bool = False
    """GENAI_PERSONAS_FROM_RELEASE: set only in images built from main, whose
    personas/ folder is main's. `personas sync` then needs no Git checkout."""

    @property
    def has_paid_backend(self) -> bool:
        return self.llm_backend == "litellm" or self.media_backend != "fake"

    @property
    def _uses_r2(self) -> bool:
        host = urlsplit(self.s3_endpoint).hostname or ""
        return host.endswith(".r2.cloudflarestorage.com")

    def check_s3_endpoint(self) -> None:
        """Raise InvalidSetting if GENAI_S3_ENDPOINT can't be an address to connect to."""
        parts = urlsplit(self.s3_endpoint)
        try:
            host = parts.hostname
            parts.port  # noqa: B018 - raises ValueError for a bad port
        except ValueError:
            host = None
        if parts.scheme not in ("http", "https") or not host or parts.username:
            raise InvalidSetting(
                "GENAI_S3_ENDPOINT must be an http(s) address with a host and no "
                "login in it, like https://<account-id>.r2.cloudflarestorage.com "
                "(or https://<account-id>.eu.r2.cloudflarestorage.com for an EU "
                "jurisdiction bucket)"
            )

    def check_credentials(self) -> None:
        """Raise MissingCredentials, naming every missing variable (never a value)."""
        if self.media_storage == "s3" and (
            self.s3_private_bucket == self.s3_public_bucket
        ):
            raise MissingCredentials(
                "GENAI_S3_PRIVATE_BUCKET and GENAI_S3_PUBLIC_BUCKET must be different"
            )
        if (
            self.media_storage == "s3"
            and self._uses_r2
            and self.cloudflare_zone_id is None
            and self.cloudflare_api_token is None
        ):
            raise MissingCredentials(
                "R2 needs GENAI_CLOUDFLARE_ZONE_ID and GENAI_CLOUDFLARE_API_TOKEN: "
                "Cloudflare caches its files, so removed ones must be purged"
            )
        if (self.cloudflare_zone_id is None) != (self.cloudflare_api_token is None):
            raise MissingCredentials(
                "set both GENAI_CLOUDFLARE_ZONE_ID and GENAI_CLOUDFLARE_API_TOKEN, "
                "or neither: removed media must be purged from the CDN"
            )
        if self.media_backend != "fake" and self.llm_backend == "fake":
            raise MissingCredentials(
                f"GENAI_MEDIA_BACKEND={self.media_backend} needs "
                "GENAI_LLM_BACKEND=litellm: a fake LLM can't check real media"
            )
        required: dict[str, SecretStr | None] = {}
        if self.llm_backend == "litellm":
            required["ANTHROPIC_API_KEY"] = self.anthropic_api_key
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
