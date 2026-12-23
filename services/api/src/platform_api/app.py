"""The app. Run with: uv run uvicorn --factory platform_api.app:create_app"""

import asyncio
import hashlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from platform_api.apple import AppleVerifier, RemoteAppleVerifier
from platform_api.context import Services
from platform_api.email.codes import EmailKeys
from platform_api.email.fake import FakeSender
from platform_api.email.resend import ResendSender
from platform_api.email.sender import EmailSender
from platform_api.media import mount_placeholders
from platform_api.media_files import MediaFiles
from platform_api.moderation.classifier import Classifier, RemoteClassifier
from platform_api.moderation.service import Moderator
from platform_api.private_files import PrivateFiles
from platform_api.problems import install_handlers
from platform_api.queries import popularity
from platform_api.queries.expiry import sweep
from platform_api.rate_limit import RateLimiter
from platform_api.routes import media_router, router, spawn_media_router
from platform_api.security import AccessTokens, Passwords
from platform_api.settings import Settings, get_settings
from platform_api.spawn_links import SpawnLinks
from platform_api.vision.client import Listener, RemoteListener

API_PREFIX = "/v0"


logger = logging.getLogger("platform_api")


async def _sweep_forever(services: Services) -> None:
    """Erase unconfirmed accounts that are too old (ADR 0060), now and then."""
    while True:
        await asyncio.sleep(services.settings.sweep_interval_s)
        try:
            erased = await sweep(services)
        except Exception as error:  # noqa: BLE001 - a failed sweep is tried again later
            logger.warning("the account sweep failed (%s)", type(error).__name__)
        else:
            if erased:
                logger.info("erased %d unconfirmed accounts", erased)


POPULARITY_DELAY_S = 120
"""Scores are computed this long after each hour."""


async def _score_forever(services: Services) -> None:
    """Score the genials a little after every hour (ADR 0073)."""
    while True:
        now = datetime.now(UTC)
        next_hour = popularity.hour_of(now) + timedelta(hours=1)
        await asyncio.sleep((next_hour - now).total_seconds() + POPULARITY_DELAY_S)
        try:
            scored = await popularity.refresh(services)
        except Exception as error:  # noqa: BLE001 - the next hour tries again
            logger.warning("scoring the genials failed (%s)", type(error).__name__)
        else:
            logger.info("scored %d genials", scored)


def create_app(
    settings: Settings | None = None,
    classifier: Classifier | None = None,
    mailer: EmailSender | None = None,
    apple: AppleVerifier | None = None,
    listener: Listener | None = None,
) -> FastAPI:
    """Raises InvalidConfiguration if the settings can't work. `classifier`, `mailer`,
    `apple` and `listener` replace the configured ones (tests)."""
    config = settings or get_settings()
    config.check()
    assert config.jwt_secret is not None  # checked just above
    tokens = AccessTokens(config.jwt_secret)
    spawn_links = SpawnLinks.from_secret(config.jwt_secret, config.spawn_link_ttl_s)
    local = config.media_storage == "local"
    private_files = None
    if (
        not local
        and config.s3_endpoint
        and config.s3_private_bucket
        and config.s3_access_key_id
        and config.s3_secret_access_key
    ):
        private_files = PrivateFiles(
            config.s3_endpoint,
            config.s3_region,
            config.s3_private_bucket,
            config.s3_spawn_prefix,
            config.s3_access_key_id,
            config.s3_secret_access_key,
        )
    if (
        classifier is None
        and config.moderation_backend == "remote"
        and config.moderation_url
        and config.moderation_token
    ):
        classifier = RemoteClassifier(
            config.moderation_url,
            config.moderation_token,
            config.moderation_timeout_s,
            {"spawn": config.moderation_spawn_timeout_s},
        )
    if (
        listener is None
        and config.vision_backend == "remote"
        and config.moderation_url
        and config.moderation_token
    ):
        listener = RemoteListener(
            config.moderation_url, config.moderation_token, config.vision_timeout_s
        )
    email_keys = EmailKeys.from_secret(config.jwt_secret)
    if apple is None and config.apple_audiences:
        apple = RemoteAppleVerifier(config.apple_audiences)
    sender = mailer
    if sender is None:
        if config.email_backend == "resend" and config.resend_api_key:
            sender = ResendSender(
                config.resend_api_key, config.email_from, config.email_timeout_s
            )
        else:
            sender = FakeSender(log=config.email_log_fake)
    moderator = Moderator(
        classifier,
        timedelta(minutes=config.moderation_retry_minutes),
        hashlib.sha256(
            b"moderation-hash|" + config.jwt_secret.get_secret_value().encode()
        ).digest(),
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_async_engine(config.database_url, pool_pre_ping=True)
        app.state.services = Services(
            settings=config,
            sessions=async_sessionmaker(engine, expire_on_commit=False),
            tokens=tokens,
            passwords=Passwords(),
            limiter=RateLimiter(enabled=config.rate_limits),
            moderator=moderator,
            mailer=sender,
            email_keys=email_keys,
            apple=apple,
            spawn_links=spawn_links,
            files=(
                MediaFiles(config.media_dir, config.thumbnail_dir) if local else None
            ),
            private_files=private_files,
            listener=listener,
        )
        sweeper = (
            asyncio.create_task(_sweep_forever(app.state.services))
            if config.sweep_interval_s
            else None
        )
        scorer = (
            asyncio.create_task(_score_forever(app.state.services))
            if config.popularity_enabled
            else None
        )
        try:
            yield
        finally:
            for task in (sweeper, scorer):
                if task is not None:
                    task.cancel()
            await engine.dispose()

    app = FastAPI(
        title="Platform API",
        lifespan=lifespan,
        # The contract is the only API description: don't serve a generated one.
        openapi_url=None,
        redirect_slashes=False,
    )
    install_handlers(app)
    app.include_router(router, prefix=API_PREFIX)
    if local:  # otherwise the public bucket serves them
        app.include_router(media_router)  # files, not part of the contract
    if local or private_files is not None:
        # A spawn's candidate files, by short-lived links: from the local folder, or read
        # from the private bucket with a read-only key (ADR 0041).
        app.include_router(spawn_media_router)
    mount_placeholders(app)
    return app
