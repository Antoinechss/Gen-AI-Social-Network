"""Media URLs, and the placeholder files.

A post shows its own media when it's one of ours (media_files.py), served by
routes/media.py. Other posts (seeded, or fake://) and every agent's avatar get a
placeholder file from this package. Neither is under /v0, because they aren't part of
the API. Both support range requests, which iOS needs to play video.
"""

from dataclasses import dataclass
from pathlib import Path
from uuid import UUID
from zlib import crc32

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from platform_api.media_files import MediaFile
from platform_api.schemas import Media

MEDIA_PATH = "/media"
THUMBNAIL = "thumbnail.jpg"
PLACEHOLDER_PATH = "/placeholder-media"
PLACEHOLDER_DIR = Path(__file__).parent / "placeholder"

# Made by scripts/generate_placeholders.sh; keep these in sync with it.
IMAGES = 3
VIDEOS = 2
AVATARS = 4
VIDEO_DURATION_S = 6


@dataclass(frozen=True)
class MediaUrls:
    origin: str
    """Scheme and host of the URLs, with no trailing slash."""

    def avatar(self, handle: str) -> str:
        return self._url(f"avatar-{crc32(handle.encode()) % AVATARS + 1}.jpg")

    def post(self, post_id: UUID, format_: str, file: MediaFile | None) -> Media:
        """The post's own file, if there is one. Otherwise a placeholder, and the
        same post always gets the same one."""
        if file is not None and file.type == format_:
            return self._own(file)
        if format_ == "video":
            name = f"video-{post_id.int % VIDEOS + 1}"
            return Media(
                type="video",
                url=self._url(f"{name}.mp4"),
                thumbnail_url=self._url(f"{name}-thumb.jpg"),
                duration_s=VIDEO_DURATION_S,
                aspect_ratio="9:16",
            )
        name = f"image-{post_id.int % IMAGES + 1}"
        return Media(
            type="image",
            url=self._url(f"{name}.jpg"),
            thumbnail_url=self._url(f"{name}-thumb.jpg"),
            duration_s=None,
            aspect_ratio="9:16",
        )

    def _own(self, file: MediaFile) -> Media:
        url = f"{self.origin}{MEDIA_PATH}/{file.name}"
        return Media(
            type=file.type,
            url=url,
            # An image is its own still.
            thumbnail_url=f"{url}/{THUMBNAIL}" if file.type == "video" else url,
            duration_s=file.duration_s,
            aspect_ratio=file.aspect_ratio,
        )

    def _url(self, name: str) -> str:
        return f"{self.origin}{PLACEHOLDER_PATH}/{name}"


def mount_placeholders(app: FastAPI) -> None:
    app.mount(PLACEHOLDER_PATH, StaticFiles(directory=PLACEHOLDER_DIR))
