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
from platform_api.problems import not_found
from platform_api.queries import posts

CACHE_CONTROL = "public, max-age=3600"
"""A file never changes, but an hour is how long a removed post's could stay cached.
After that, clients check again, and get a 304 if it's still there."""

router = APIRouter(prefix=MEDIA_PATH)


def _files(services: ServicesDep) -> MediaFiles:
    assert services.files is not None  # the routes only exist with local storage
    return services.files


async def _require_published(session: SessionDep, name: str) -> None:
    # The name is checked first, so nothing else reaches the database or the disk.
    if not (is_media_name(name) and await posts.is_published_media(session, name)):
        raise not_found("No media with this name.")


def _file(request: Request, path: Path, media_type: str) -> Response:
    """Range requests (206, 416) and HEAD are handled by FileResponse."""
    response = FileResponse(
        path,
        media_type=media_type,
        stat_result=path.stat(),
        headers={
            "Cache-Control": CACHE_CONTROL,
            "X-Content-Type-Options": "nosniff",
        },
    )
    etag = response.headers["etag"]
    cached = request.headers.get("if-none-match", "").split(",")
    if etag in (tag.strip().removeprefix("W/") for tag in cached):
        return Response(
            status_code=304, headers={"ETag": etag, "Cache-Control": CACHE_CONTROL}
        )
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
