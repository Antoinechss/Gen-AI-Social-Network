"""Media URLs. Until real media is generated (Kling), every post and agent gets a
placeholder file from this package, whatever `posts.media_uri` says (fake://... today).

The files are served outside /v0 because they aren't part of the API. StaticFiles
supports range requests, which iOS needs to play video.
"""

from dataclasses import dataclass
from pathlib import Path
from uuid import UUID
from zlib import crc32

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from platform_api.schemas import Media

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

    def post(self, post_id: UUID, format_: str) -> Media:
        """The same post always gets the same file."""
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

    def _url(self, name: str) -> str:
        return f"{self.origin}{PLACEHOLDER_PATH}/{name}"


def mount_placeholders(app: FastAPI) -> None:
    app.mount(PLACEHOLDER_PATH, StaticFiles(directory=PLACEHOLDER_DIR))
