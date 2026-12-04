"""The moderation server: services/api sends it a text, it answers a verdict.

    GENAI_MODERATION_TOKEN=... uv run python -m genai_social.moderation

One endpoint, `POST /v1/judge`, behind a bearer token that only services/api has. It is on
the internal network only (docker-compose.alpha.yml publishes no port for it). If the judge
can't answer (budget, provider, anything) it answers 503 and nothing else: the API then
fails open for a comment or a username, and closed for a suggested genial. Nothing here logs or returns the text it was sent.
"""

import hmac
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from pydantic import SecretStr

from genai_social.moderation.judge import Judge
from genai_social.moderation.schema import JudgeRequest, SuggestionVerdict, Verdict

logger = logging.getLogger(__name__)

MAX_BODY_BYTES = 16_384
"""A text is at most 1,000 characters: a request that says it is larger is refused
before it is read."""


def create_app(token: SecretStr, judge: Judge | None = None) -> FastAPI:
    """With no `judge`, the real one (Claude Haiku through PaidCalls) is opened for the
    life of the server."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if judge is not None:
            app.state.judge = judge
            yield
            return
        from genai_social.container import open_judge

        async with open_judge() as opened:
            app.state.judge = opened
            yield

    app = FastAPI(
        title="Moderation",
        lifespan=lifespan,
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
    )

    def authorised(authorization: Annotated[str | None, Header()] = None) -> None:
        header = authorization or ""
        given = header[len("Bearer ") :] if header.startswith("Bearer ") else ""
        if not hmac.compare_digest(given.encode(), token.get_secret_value().encode()):
            raise HTTPException(401)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.middleware("http")
    async def small_bodies_only(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """Before anything is parsed, and before the token is checked."""
        length = request.headers.get("content-length", "")
        if length.isdigit() and int(length) > MAX_BODY_BYTES:
            return Response(status_code=413)
        return await call_next(request)

    @app.post("/v1/judge", dependencies=[Depends(authorised)])
    async def judge_text(
        request: Request, body: JudgeRequest
    ) -> Verdict | SuggestionVerdict:
        try:
            return await request.app.state.judge.judge(body.text, body.kind)
        except Exception as exc:  # noqa: BLE001 - the API fails open on any failure
            # The class only: a provider's message can quote the request.
            logger.warning("moderation unavailable: %s", type(exc).__name__)
            raise HTTPException(503) from None

    return app


def create_configured_app() -> FastAPI:
    """For uvicorn --factory."""
    from genai_social.settings import get_settings

    token = get_settings().moderation_token
    if token is None:
        raise SystemExit("GENAI_MODERATION_TOKEN is not set")
    return create_app(token)
