"""One voice note, from request to answer. The order spends least: who is asking, the file
itself, the gates and the day's count, then the paid call, with no database connection held."""

from typing import get_args

from fastapi import Request
from fastapi.security import HTTPAuthorizationCredentials

from platform_api import schemas
from platform_api.context import Services, check_exists
from platform_api.problems import (
    audio_invalid,
    audio_no_speech,
    audio_too_large,
    sign_in_required,
    unauthorized,
    unsupported_media_type,
    vision_unavailable,
)
from platform_api.queries import vision
from platform_api.vision.audio import duration_s
from platform_api.vision.client import ListenerDown, NoSpeech

MAX_BYTES = 2 * 1024 * 1024
TYPES = {
    "audio/mp4": "audio/mp4",
    "audio/m4a": "audio/mp4",
    "audio/x-m4a": "audio/mp4",
    "audio/aac": "audio/aac",
}
MIN_S, MAX_S = 10.0, 30.0
SLACK_S = 0.5
"""A recorder stopped at 30 s writes a few frames more, and one at 10 s a few less."""


async def _body(request: Request) -> bytes:
    """The body, in memory, never more than the limit of it."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_BYTES:
        raise audio_too_large()
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_BYTES:
            raise audio_too_large()
    return bytes(data)


async def express(
    request: Request,
    services: Services,
    credentials: HTTPAuthorizationCredentials | None,
) -> schemas.ExpressedVision:
    if credentials is None:
        raise unauthorized(
            "missing_token", "Missing token", "Send a bearer access token."
        )
    identity = services.tokens.read(credentials.credentials)
    async with services.sessions() as session:
        await check_exists(session, identity)
    if identity.kind != "user":
        raise sign_in_required()
    services.limiter.hit("vision", str(identity.id))
    listener = services.listener
    if listener is None:
        raise vision_unavailable()
    header = request.headers.get("content-type", "")
    kind = TYPES.get(header.split(";")[0].strip().lower())
    if kind is None:
        raise unsupported_media_type()
    audio = await _body(request)
    try:
        seconds = duration_s(audio, kind)
    except ValueError:
        raise audio_invalid() from None
    if not MIN_S - SLACK_S <= seconds <= MAX_S + SLACK_S:
        raise audio_invalid()
    async with services.sessions() as session:
        left = await vision.admit(session, identity.id, services.settings)
        await session.commit()  # counted, whatever comes of the call
    silent = False
    try:
        heard = await listener.listen(audio, kind)
    except NoSpeech:
        silent = True
    except ListenerDown:
        raise vision_unavailable() from None
    if silent:
        raise audio_no_speech()
    suggestions = heard.suggestions
    fields: tuple[schemas.SpawnField, ...] = get_args(schemas.SpawnField)
    return schemas.ExpressedVision(
        transcript=heard.transcript,
        suggestions=suggestions,
        missing=[name for name in fields if getattr(suggestions, name) is None],
        uses_left_today=left,
    )
