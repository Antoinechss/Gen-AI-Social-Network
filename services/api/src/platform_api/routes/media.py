"""The files behind published posts' media URLs, with local storage (with object
storage, these routes don't exist: the public bucket serves the files).

Not under /v0, and without a token: image views and video players load these URLs
themselves. Only a published post's file is served, whoever knows its name.
"""

from pathlib import Path

from fastapi import APIRouter, Request, Response
from fastapi.responses import FileResponse

from platform_api.context import ServicesDep, SessionDep
from platform_api.media import MEDIA_PATH, THUMBNAIL
from platform_api.media_files import MediaFiles, content_type, is_media_name
from platform_api.private_files import StorageUnavailable
from platform_api.problems import files_unavailable, not_found
from platform_api.queries import posts
from platform_api.spawn_links import SPAWN_MEDIA_PATH

CACHE_CONTROL = "public, max-age=31536000, immutable"
"""A file never changes under its name (a UUID): phones keep it for a year, like the public
bucket's (ADR 0057). A removed post's file stops being served at once; a client that already
has it keeps it."""

PRIVATE_CACHE_CONTROL = "private, no-store"

router = APIRouter(prefix=MEDIA_PATH)
spawn_router = APIRouter(prefix=SPAWN_MEDIA_PATH)


def _files(services: ServicesDep) -> MediaFiles:
    assert services.files is not None  # the routes only exist with local storage
    return services.files


async def _require_published(session: SessionDep, name: str) -> None:
    # The name is checked first, so nothing else reaches the database or the disk.
    if not (is_media_name(name) and await posts.is_published_media(session, name)):
        raise not_found("No media with this name.")


def _file(
    request: Request, path: Path, media_type: str, cache: str = CACHE_CONTROL
) -> Response:
    """Range requests (206, 416) and HEAD are handled by FileResponse."""
    response = FileResponse(
        path,
        media_type=media_type,
        stat_result=path.stat(),
        headers={
            "Cache-Control": cache,
            "X-Content-Type-Options": "nosniff",
        },
    )
    etag = response.headers["etag"]
    cached = request.headers.get("if-none-match", "").split(",")
    if etag in (tag.strip().removeprefix("W/") for tag in cached):
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": cache})
    return response


@router.api_route("/{name}", methods=["GET", "HEAD"])
async def get_media(
    request: Request, services: ServicesDep, session: SessionDep, name: str
) -> Response:
    await _require_published(session, name)
    path = _files(services).path(name)
    if path is None:
        raise not_found("No media with this name.")
    return _file(request, path, content_type(name))


@router.api_route(f"/{{name}}/{THUMBNAIL}", methods=["GET", "HEAD"])
async def get_media_thumbnail(
    request: Request, services: ServicesDep, session: SessionDep, name: str
) -> Response:
    """A video's still image."""
    await _require_published(session, name)
    files = _files(services)
    file = await files.describe(name)
    if file is None or file.type != "video":
        raise not_found("No media with this name.")
    return _file(request, files.thumbnail_path(name), "image/jpeg")


@spawn_router.api_route("/{expires}/{signature}/{name}", methods=["GET", "HEAD"])
async def get_spawn_media(
    request: Request, services: ServicesDep, expires: int, signature: str, name: str
) -> Response:
    """A candidate look or voice sample of someone's spawn, through a link that
    `GET /spawn/genials/{id}` minted. Private, and gone after ten minutes. From the local
    folder, or, with object storage, read from the private bucket with a read-only key
    (ADR 0041), range requests included, so a voice sample or clip plays."""
    if not services.spawn_links.valid(expires, signature, name):
        raise not_found("No media with this name.")
    if services.files is not None:
        path = services.files.path(name)
        if path is None:
            raise not_found("No media with this name.")
        return _file(request, path, content_type(name), PRIVATE_CACHE_CONTROL)
    private = services.private_files
    assert private is not None  # the route only exists with one of the two
    try:
        file = await private.get(
            name,
            head=request.method == "HEAD",
            byte_range=request.headers.get("range"),
        )
    except StorageUnavailable:
        raise files_unavailable() from None
    if file is None:
        raise not_found("No media with this name.")
    headers = {
        "Cache-Control": PRIVATE_CACHE_CONTROL,
        "X-Content-Type-Options": "nosniff",
        "Accept-Ranges": "bytes",
    }
    if file.content_range:
        headers["Content-Range"] = file.content_range
    return Response(file.body, file.status, headers, media_type=content_type(name))
