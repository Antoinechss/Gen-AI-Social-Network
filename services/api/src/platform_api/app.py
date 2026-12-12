"""The app. Run with: uv run uvicorn --factory platform_api.app:create_app"""

import hashlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from platform_api.context import Services
from platform_api.media import mount_placeholders
from platform_api.media_files import MediaFiles
from platform_api.moderation.classifier import Classifier, RemoteClassifier
from platform_api.moderation.service import Moderator
from platform_api.problems import install_handlers
from platform_api.rate_limit import RateLimiter
from platform_api.routes import media_router, router, spawn_media_router
from platform_api.security import AccessTokens, Passwords
from platform_api.settings import Settings, get_settings
from platform_api.spawn_links import SpawnLinks

API_PREFIX = "/v0"


def create_app(
    settings: Settings | None = None, classifier: Classifier | None = None
) -> FastAPI:
    """Raises InvalidConfiguration if the settings can't work. `classifier` replaces the
    configured one (tests)."""
    config = settings or get_settings()
    config.check()
    assert config.jwt_secret is not None  # checked just above
    tokens = AccessTokens(config.jwt_secret)
    spawn_links = SpawnLinks.from_secret(config.jwt_secret, config.spawn_link_ttl_s)
    local = config.media_storage == "local"
    if (
        classifier is None
        and config.moderation_backend == "remote"
        and config.moderation_url
        and config.moderation_token
    ):
        classifier = RemoteClassifier(
            config.moderation_url, config.moderation_token, config.moderation_timeout_s
        )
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
            spawn_links=spawn_links,
            files=(
                MediaFiles(config.media_dir, config.thumbnail_dir) if local else None
            ),
        )
        try:
            yield
        finally:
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
        # Candidate files, by short-lived links. With object storage there is no route yet:
        # this service has no keys to the private bucket (docs/plans/spawn-wiring.md).
        app.include_router(spawn_media_router)
    mount_placeholders(app)
    return app
