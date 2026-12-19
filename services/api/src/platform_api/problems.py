"""RFC 9457 errors: every error response is application/problem+json."""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

TYPE_BASE = "https://docs.example.com/problems/"

UNION_TAGS = frozenset({"<email>", "<oauth>"})
"""Pydantic adds the tag of a tagged union (schemas.py) to error locations. These
can't be mistaken for field names, so they can be removed from pointers."""


class Problem(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        title: str,
        detail: str | None = None,
        *,
        errors: Sequence[tuple[str, str]] = (),
        headers: Mapping[str, str] | None = None,
        extra: Mapping[str, str] | None = None,
    ) -> None:
        """`errors` are (JSON Pointer, message) pairs; `extra` members are added to
        the body, and must be in the contract's Problem."""
        super().__init__(code)
        self.status = status
        self.code = code
        self.title = title
        self.detail = detail
        self.errors = errors
        self.headers = headers
        self.extra = extra

    def response(self, request: Request) -> JSONResponse:
        body: dict[str, Any] = {
            "type": TYPE_BASE + self.code.replace("_", "-"),
            "title": self.title,
            "status": self.status,
            "code": self.code,
            # Starlette decodes the path, but this must be a valid URI reference.
            "instance": quote(request.url.path),
        }
        if self.detail is not None:
            body["detail"] = self.detail
        body.update(self.extra or {})
        if self.errors:
            body["errors"] = [
                {"pointer": pointer, "message": message}
                for pointer, message in self.errors
            ]
        return JSONResponse(
            body,
            status_code=self.status,
            headers=dict(self.headers or {}),
            media_type="application/problem+json",
        )


def unauthorized(code: str, title: str, detail: str) -> Problem:
    return Problem(401, code, title, detail, headers={"WWW-Authenticate": "Bearer"})


def invalid_credentials() -> Problem:
    return unauthorized(
        "invalid_credentials",
        "Invalid credentials",
        "The email, password or identity token is not valid.",
    )


def invalid_token() -> Problem:
    return unauthorized(
        "invalid_token", "Invalid token", "Start a new session or log in again."
    )


def account_too_new() -> Problem:
    return Problem(
        403,
        "account_too_new",
        "Account too new",
        "New accounts can vote after a day.",
    )


def sign_in_required() -> Problem:
    return Problem(
        403,
        "sign_in_required",
        "Sign in required",
        "Create an account or log in to do this.",
    )


def account_banned(
    detail: str = "This account is banned. See your restrictions to appeal.",
) -> Problem:
    return Problem(403, "account_banned", "Account banned", detail)


def muted(until: datetime) -> Problem:
    return Problem(
        403,
        "muted",
        "Muted",
        "You can't comment until your mute ends.",
        extra={"until": until.astimezone(UTC).isoformat().replace("+00:00", "Z")},
    )


def not_found(detail: str = "There is nothing here.") -> Problem:
    return Problem(404, "not_found", "Not found", detail)


def username_taken() -> Problem:
    return Problem(409, "username_taken", "Username taken", "Choose another username.")


def validation_failed(*errors: tuple[str, str]) -> Problem:
    return Problem(
        422,
        "validation_failed",
        "Validation failed",
        "One or more fields are invalid.",
        errors=errors,
    )


def spawn_blocked(reason: str) -> Problem:
    """The form was judged and refused: nothing is kept. `reason` is a fixed sentence."""
    return Problem(422, "spawn_blocked", "Spawn blocked", reason)


def spawner_code_required() -> Problem:
    return Problem(
        403,
        "spawner_code_required",
        "Tester code required",
        "Spawning is invite-only during the alpha. Enter your tester code to unlock it.",
    )


def spawn_limit_reached() -> Problem:
    return Problem(
        403,
        "spawn_limit_reached",
        "No genial left",
        "You have already spawned your genial.",
    )


def spawner_code_invalid() -> Problem:
    reason = "This code does not work. Check it and try again."
    return Problem(
        422,
        "spawner_code_invalid",
        "Invalid code",
        reason,
        errors=[("/code", reason)],
    )


def spawner_code_revoked() -> Problem:
    reason = "This code was withdrawn. Ask for another one."
    return Problem(
        422,
        "spawner_code_revoked",
        "Code withdrawn",
        reason,
        errors=[("/code", reason)],
    )


def spawner_code_used() -> Problem:
    return Problem(
        409,
        "spawner_code_used",
        "Code already used",
        "This code was already used. Ask for another one.",
    )


def already_spawner() -> Problem:
    return Problem(
        409,
        "already_spawner",
        "Already a spawner",
        "You can already spawn a genial. Keep the code for someone else.",
    )


def active_spawn(spawn_id: UUID) -> Problem:
    return Problem(
        409,
        "active_spawn",
        "A spawn is already in progress",
        str(spawn_id),  # the id of that spawn, as the contract says
    )


def spawns_paused() -> Problem:
    return Problem(
        503,
        "spawns_paused",
        "Spawning is paused",
        "New genials are paused for a moment. Try again soon.",
        headers={"Retry-After": "300"},
    )


def audio_too_large() -> Problem:
    return Problem(
        413,
        "audio_too_large",
        "Voice note too large",
        "A voice note can be at most 2 MB.",
    )


def unsupported_media_type() -> Problem:
    return Problem(
        415,
        "unsupported_media_type",
        "Unsupported audio type",
        "Send an .m4a or .aac recording.",
    )


def audio_invalid() -> Problem:
    return Problem(
        422,
        "audio_invalid",
        "Voice note can't be used",
        "Record between 10 and 30 seconds.",
    )


def audio_no_speech() -> Problem:
    return Problem(
        422,
        "audio_no_speech",
        "Nothing was heard",
        "We could not hear any words. Try again somewhere quieter.",
    )


def vision_unavailable() -> Problem:
    return Problem(
        503,
        "vision_unavailable",
        "Voice notes unavailable",
        "We could not listen to your note. Fill in the form, or try again later.",
        headers={"Retry-After": "60"},
    )


def moderation_unavailable() -> Problem:
    """The judge didn't answer: the form was not judged, which is not a refusal."""
    return Problem(
        503,
        "moderation_unavailable",
        "Moderation unavailable",
        "We could not check your form. Try again in a moment.",
        headers={"Retry-After": "60"},
    )


def files_unavailable() -> Problem:
    """The store that holds a spawn's candidate files didn't answer."""
    return Problem(
        503,
        "files_unavailable",
        "Files are unavailable",
        "This file can't be loaded for a moment. Try again soon.",
        headers={"Retry-After": "5"},
    )


def spawn_not_ready() -> Problem:
    return Problem(
        409,
        "spawn_not_ready",
        "Spawn not ready",
        "The looks aren't ready, or another pick was already made.",
    )


def spawn_expired() -> Problem:
    return Problem(
        409,
        "spawn_expired",
        "Spawn expired",
        "This spawn expired after 72 hours. Start again.",
    )


def no_tries_left() -> Problem:
    return Problem(
        409, "no_tries_left", "No tries left", "Pick one of the looks you have."
    )


def not_enough_sparks(cost: int, balance: int) -> Problem:
    return Problem(
        409,
        "not_enough_sparks",
        "Not enough Sparks",
        f"This costs {cost} Sparks and you have {balance}.",
    )


def purchases_disabled() -> Problem:
    return Problem(
        403,
        "purchases_disabled",
        "Purchases are off",
        "Plans are granted by the team during the alpha.",
    )


def sharing_disabled() -> Problem:
    return Problem(
        403,
        "sharing_disabled",
        "Sharing is off",
        "Sharing is not available yet.",
    )


def genial_not_live() -> Problem:
    return Problem(
        409,
        "genial_not_live",
        "Genial not live",
        "Your genial can post once its intro is approved.",
    )


def rate_limited(retry_after_s: int) -> Problem:
    return Problem(
        429,
        "rate_limited",
        "Too many requests",
        f"Slow down and retry in {retry_after_s} seconds.",
        headers={"Retry-After": str(retry_after_s)},
    )


def _pointer(location: Sequence[str | int]) -> str:
    parts = (str(part).replace("~", "~0").replace("/", "~1") for part in location)
    return "".join(f"/{part}" for part in parts)


def _field_error(error: Mapping[str, Any]) -> tuple[str, str]:
    location = [part for part in error["loc"][1:] if part not in UNION_TAGS]
    if error["type"] == "json_invalid":
        return "", "The body must be valid JSON."
    if error["type"].startswith("union_tag"):
        return "/method", "Choose a sign-in method."
    return _pointer(location), error["msg"]


def from_validation_error(error: RequestValidationError) -> Problem:
    errors = error.errors()
    if any(e["loc"][0] == "path" for e in errors):  # e.g. an id that isn't a UUID
        return not_found()
    return validation_failed(*(_field_error(e) for e in errors))


def from_http_exception(error: HTTPException) -> Problem:
    """Errors raised by the framework itself, e.g. for unknown routes."""
    if error.status_code == 404:
        return not_found()
    if error.status_code == 400:  # FastAPI couldn't decode the body
        return validation_failed(("", "The body must be valid JSON."))
    title = str(error.detail)
    code = title.lower().replace(" ", "_")
    return Problem(error.status_code, code, title, headers=error.headers)


def install_handlers(app: FastAPI) -> None:
    @app.exception_handler(Problem)
    async def problem(request: Request, error: Problem) -> JSONResponse:
        return error.response(request)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError) -> JSONResponse:
        return from_validation_error(error).response(request)

    @app.exception_handler(HTTPException)
    async def http(request: Request, error: HTTPException) -> JSONResponse:
        return from_http_exception(error).response(request)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, error: Exception) -> JSONResponse:
        # Starlette re-raises it after responding, so the server logs the traceback.
        return Problem(
            500, "internal_error", "Internal error", "Something went wrong."
        ).response(request)


def email_not_confirmed() -> Problem:
    return Problem(
        403,
        "email_not_confirmed",
        "Email not confirmed",
        "Confirm your email to comment, nudge or spawn.",
    )


def wrong_password() -> Problem:
    return Problem(
        403, "wrong_password", "Wrong password", "The password is not right."
    )


def invalid_code() -> Problem:
    """Wrong, expired, used or never sent: one answer for all of them."""
    reason = "This code is not valid."
    return Problem(
        422,
        "invalid_code",
        "Invalid code",
        "This code is not valid. Ask for a new one.",
        errors=[("/code", reason)],
    )


def too_many_attempts() -> Problem:
    return Problem(
        429,
        "too_many_attempts",
        "Too many tries",
        "Ask for a new code.",
        headers={"Retry-After": "60"},
    )


def email_already_confirmed() -> Problem:
    return Problem(
        409,
        "email_already_confirmed",
        "Email already confirmed",
        "This email is already confirmed.",
    )
