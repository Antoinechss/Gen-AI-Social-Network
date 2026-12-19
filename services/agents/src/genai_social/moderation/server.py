"""The moderation server: services/api sends it a text, it answers a verdict. It is the one
service the API can ask for a paid model call, so it also takes the voice notes of "Express
your vision" (`POST /v1/vision`, ADR 0065).

    GENAI_MODERATION_TOKEN=... uv run python -m genai_social.moderation

Behind a bearer token that only services/api has, and on
the internal network only (docker-compose.alpha.yml publishes no port for it). If the judge
can't answer (budget, provider, anything) it answers 503 and nothing else: the API then
fails open for a comment or a username, and closed for a spawn form. Nothing here logs or returns
the text it was sent. A voice note is held in memory for its request only, never written, and
neither it nor what was heard is logged. `422` means nothing could be heard in it.
"""

import hmac
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from pydantic import SecretStr

from genai_social.moderation.judge import Judge
from genai_social.moderation.schema import JudgeRequest, SpawnVerdict, Verdict
from genai_social.vision.assistant import NoSpeech, VisionAssistant
from genai_social.vision.schema import AUDIO_TYPES, MAX_AUDIO_BYTES, VisionAnswer

logger = logging.getLogger(__name__)

MAX_BODY_BYTES = 16_384
"""A text is at most 1,000 characters: a request that says it is larger is refused
before it is read."""


def create_app(
    token: SecretStr,
    judge: Judge | None = None,
    vision: VisionAssistant | None = None,
) -> FastAPI:
    """With no `judge`, the real judge and voice-note assistant (through PaidCalls) are
    opened for the life of the server. With one, `vision` is used as given."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if judge is not None:
            app.state.judge, app.state.vision = judge, vision
            yield
            return
        from genai_social.container import open_judge, open_vision

        async with open_judge() as opened, open_vision() as assistant:
            app.state.judge, app.state.vision = opened, assistant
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
        most = MAX_AUDIO_BYTES if request.url.path == "/v1/vision" else MAX_BODY_BYTES
        if length.isdigit() and int(length) > most:
            return Response(status_code=413)
        return await call_next(request)

    @app.post("/v1/judge", dependencies=[Depends(authorised)])
    async def judge_text(
        request: Request, body: JudgeRequest
    ) -> Verdict | SpawnVerdict:
        try:
            return await request.app.state.judge.judge(body.text, body.kind)
        except Exception as exc:  # noqa: BLE001 - the API fails open on any failure
            # The class only: a provider's message can quote the request.
            logger.warning("moderation unavailable: %s", type(exc).__name__)
            raise HTTPException(503) from None

    @app.post("/v1/vision", dependencies=[Depends(authorised)])
    async def listen(request: Request) -> VisionAnswer:
        kind = request.headers.get("content-type", "")
        if kind not in AUDIO_TYPES:
            raise HTTPException(415)
        audio = bytearray()
        async for chunk in request.stream():
            audio += chunk
            if len(audio) > MAX_AUDIO_BYTES:  # sent without a length
                raise HTTPException(413)
        assistant: VisionAssistant | None = request.app.state.vision
        if assistant is None:
            raise HTTPException(503)
        try:
            return await assistant.listen(bytes(audio), kind)
        except NoSpeech:
            raise HTTPException(422) from None
        except Exception as exc:  # noqa: BLE001 - the API answers that it isn't available
            # The class only: a provider's message can quote the request.
            logger.warning("voice notes unavailable: %s", type(exc).__name__)
            raise HTTPException(503) from None

    return app


def create_configured_app() -> FastAPI:
    """For uvicorn --factory."""
    from genai_social.settings import get_settings

    token = get_settings().moderation_token
    if token is None:
        raise SystemExit("GENAI_MODERATION_TOKEN is not set")
    return create_app(token)
