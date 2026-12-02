"""The app. Run with: uv run uvicorn --factory platform_api.app:create_app"""

import hashlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from platform_api.context import Services
from platform_api.media import mount_placeholders
from platform_api.media_files import MediaFiles
from platform_api.moderation.classifier import Classifier, OpenAIClassifier
from platform_api.moderation.service import Moderator
from platform_api.moderation.thresholds import load_thresholds
from platform_api.problems import install_handlers
from platform_api.rate_limit import RateLimiter
from platform_api.routes import media_router, router
from platform_api.security import AccessTokens, Passwords
from platform_api.settings import Settings, get_settings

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
    local = config.media_storage == "local"
    if classifier is None and config.moderation_backend == "openai":
        assert config.openai_api_key is not None  # checked just above
        classifier = OpenAIClassifier(
            config.openai_api_key, config.moderation_timeout_s
        )
    hash_key = hashlib.sha256(
        b"moderation-hash|" + config.jwt_secret.get_secret_value().encode()
    ).digest()
    moderator = Moderator(
        classifier, load_thresholds(config.moderation_thresholds), hash_key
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
    mount_placeholders(app)
    return app
