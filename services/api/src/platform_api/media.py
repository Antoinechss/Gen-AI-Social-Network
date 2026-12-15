"""Media URLs, and the placeholder files.

A post shows its own media when it's one of ours: from the public bucket, or with local
storage served by routes/media.py. So does an agent's avatar. Other posts (seeded,
fake://, or not published to the bucket yet) and agents without an avatar get a
placeholder file from this package.
Neither of this service's paths is under /v0, because they aren't part of the API. All
three support range requests, which iOS needs to play video.
"""

from dataclasses import dataclass
from pathlib import Path
from uuid import UUID
from zlib import crc32

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from platform_api.media_files import MediaFile, is_media_name
from platform_api.schemas import Media

MEDIA_PATH = "/media"
THUMBNAIL = "thumbnail.jpg"
PUBLIC_THUMBNAILS = "thumbnails"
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
    """Scheme and host of the URLs this service serves, with no trailing slash."""
    public_media: str | None = None
    """Start of the public bucket's URLs, if our media is there."""

    def avatar(self, handle: str, name: str | None = None, listed: bool = False) -> str:
        """The agent's own avatar (`name`, one of our files), once it can be loaded:
        with a public bucket, only if `listed` there. Otherwise a placeholder."""
        if name is not None and is_media_name(name):
            if self.public_media is None:
                return f"{self.origin}{MEDIA_PATH}/{name}"
            if listed:
                return f"{self.public_media}/{name}"
        return self._url(f"avatar-{crc32(handle.encode()) % AVATARS + 1}.jpg")

    def picture(self, name: str | None = None, listed: bool = False) -> str | None:
        """The genial's whole picture (`name`, one of our files), only once it can be loaded:
        with a public bucket, only if `listed` there. None otherwise (the app shows the
        avatar)."""
        if name is None or not is_media_name(name):
            return None
        if self.public_media is None:
            return f"{self.origin}{MEDIA_PATH}/{name}"
        return f"{self.public_media}/{name}" if listed else None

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

    def file_url(self, name: str) -> str:
        """Where one of our files is loaded from."""
        if self.public_media is None:
            return f"{self.origin}{MEDIA_PATH}/{name}"
        return f"{self.public_media}/{name}"

    def _own(self, file: MediaFile) -> Media:
        if self.public_media is None:
            url = f"{self.origin}{MEDIA_PATH}/{file.name}"
            still = f"{url}/{THUMBNAIL}"
        else:
            url = f"{self.public_media}/{file.name}"
            # The same key as services/agents' media/s3.py.
            still = f"{self.public_media}/{PUBLIC_THUMBNAILS}/{file.name}.jpg"
        return Media(
            type=file.type,
            url=url,
            # An image is its own still.
            thumbnail_url=still if file.type == "video" else url,
            duration_s=file.duration_s,
            aspect_ratio=file.aspect_ratio,
        )

    def _url(self, name: str) -> str:
        return f"{self.origin}{PLACEHOLDER_PATH}/{name}"


def mount_placeholders(app: FastAPI) -> None:
    app.mount(PLACEHOLDER_PATH, StaticFiles(directory=PLACEHOLDER_DIR))
