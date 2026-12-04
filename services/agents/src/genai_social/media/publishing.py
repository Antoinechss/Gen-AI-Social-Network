"""Keeping the public bucket to exactly the files of published posts.

A file is copied there when its post is published, and deleted (with the CDN's copy
purged) when no published post shows it any more. platform.public_media lists what the
API may link to. `sync` repairs whatever a failure or a change in the database left.
See docs/decisions/0018-object-storage.md.
"""

import asyncio
import logging
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import MediaSyncResult
from genai_social.media.cdn import CdnPurger
from genai_social.media.frames import Frames
from genai_social.media.s3 import THUMBNAILS, PublicBucket, thumbnail_key
from genai_social.media.storage import NAME, MediaStorage, media_name

logger = logging.getLogger(__name__)

# The contract's aspect ratios, as in services/api's media_files.py.
ASPECT_RATIOS = {"1:1": 1, "4:5": 4 / 5, "9:16": 9 / 16, "16:9": 16 / 9}
THUMBNAIL_AT_S = 0.5
"""Close to the start, as it shows while the video loads, but past a blank frame."""
THUMBNAIL_MAX_SIDE = 1280


def closest_aspect_ratio(width: int, height: int) -> str:
    """Compared as ratios, so wide and tall are alike."""
    ratio = math.log(width / height)
    return min(ASPECT_RATIOS, key=lambda a: abs(math.log(ASPECT_RATIOS[a]) - ratio))


@dataclass(frozen=True)
class PublicFile:
    name: str
    aspect_ratio: str
    duration_s: float | None
    """None for images."""
    width: int | None = None
    height: int | None = None


class PublicMediaIndex(Protocol):
    async def published(self) -> frozenset[str]: ...

    async def is_published(self, name: str) -> bool: ...

    async def listed(self) -> frozenset[str]: ...

    async def add(self, file: PublicFile) -> bool: ...

    async def remove(self, name: str) -> None: ...


class NoPublicMedia:
    """For the local storage that tests use: the API serves the files itself."""

    async def publish(self, media_uri: str) -> None:
        return

    async def withdraw(self, media_uri: str) -> None:
        return

    async def sync(self) -> MediaSyncResult:
        return MediaSyncResult()


def _name_of(key: str) -> str | None:
    """The media name a public key belongs to; None for a key we never write."""
    if key.startswith(THUMBNAILS):
        key = key.removeprefix(THUMBNAILS).removesuffix(".jpg")
    return key if NAME.match(key) else None


class BucketPublicMedia:
    def __init__(
        self,
        *,
        storage: MediaStorage,
        bucket: PublicBucket,
        index: PublicMediaIndex,
        frames: Callable[[], Frames],
        cdn: CdnPurger,
        public_url: str,
    ) -> None:
        """`frames` is only called when a file is published: it needs ffmpeg."""
        self._storage = storage
        self._bucket = bucket
        self._index = index
        self._frames = frames
        self._cdn = cdn
        self._public_url = public_url.rstrip("/")
        self._uploads: set[asyncio.Task[None]] = set()

    async def publish(self, media_uri: str) -> None:
        name = media_name(media_uri)
        if name is None or not await self._index.is_published(name):
            return
        upload = asyncio.create_task(self._upload_and_list(name))
        self._uploads.add(upload)  # kept until done, even if our caller gives up
        upload.add_done_callback(self._finished)
        # A copy running in a thread can't be stopped. Cancelling us (the approval
        # hook's timeout) must not skip what comes after it: listing the file, or
        # deleting it again if its post was removed meanwhile.
        await asyncio.shield(upload)

    def _finished(self, upload: "asyncio.Task[None]") -> None:
        self._uploads.discard(upload)
        if not upload.cancelled() and (error := upload.exception()):
            logger.warning("a public media upload failed: %s", error)

    async def _upload_and_list(self, name: str) -> None:
        listed = False
        try:
            listed = await self._index.add(await self._upload(name))
        finally:
            # Removed while we were uploading it, or something failed part way:
            # nothing unlisted stays public.
            if not listed:
                await self._delete(name)

    async def _upload(self, name: str) -> PublicFile:
        path = await asyncio.to_thread(self._storage.path, f"media://{name}")
        frames = self._frames()
        duration = None
        if name.endswith(".mp4"):
            info = await frames.video_info(path)
            if not (math.isfinite(info.duration_s) and info.duration_s > 0):
                raise StepFailed(f"{name} has no length")
            duration = round(info.duration_s, 3)
            width, height = info.width, info.height
            still = await frames.still(
                path, min(THUMBNAIL_AT_S, duration / 2), THUMBNAIL_MAX_SIDE
            )
            await asyncio.to_thread(self._bucket.put_thumbnail, name, still.data)
        else:
            width, height = await frames.image_size(path)
        if width <= 0 or height <= 0:
            raise StepFailed(f"{name} has no size")
        await asyncio.to_thread(self._bucket.copy_from_private, name)
        ratio = closest_aspect_ratio(width, height)
        return PublicFile(name, ratio, duration, width, height)

    async def withdraw(self, media_uri: str) -> None:
        name = media_name(media_uri)
        if name is None or await self._index.is_published(name):
            return
        await self._delete(name)

    async def _delete(self, name: str) -> None:
        keys = [name]
        if name.endswith(".mp4"):
            keys.append(thumbnail_key(name))
        await asyncio.to_thread(self._bucket.delete, tuple(keys))
        urls = [f"{self._public_url}/{key}" for key in keys]
        await asyncio.to_thread(self._cdn.purge, urls)
        # Last: a listed file that is gone is removed again by the next sync, so a
        # purge that failed is retried.
        await self._index.remove(name)

    async def sync(self) -> MediaSyncResult:
        # The bucket before the database: a file is only uploaded after its post is
        # published, so anything seen here that isn't published really must go.
        keys = await asyncio.to_thread(self._bucket.keys)
        listed = await self._index.listed()
        published = await self._index.published()
        stored = {key: _name_of(key) for key in keys}
        for key, name in stored.items():
            if name is None:
                logger.warning("unknown file in the public bucket: %r", key)
        present = {name for name in stored.values() if name is not None}
        added = removed = failed = 0
        for name in sorted((present | listed) - published):
            try:
                await self._delete(name)
                removed += 1
            except Exception as exc:  # noqa: BLE001  (one failure mustn't stop the others)
                logger.error("couldn't remove public media %s: %s", name, exc)
                failed += 1
        # Missing: not listed, or listed with the file gone.
        missing = (published - listed) | {n for n in published if n not in stored}
        for name in sorted(n for n in missing if NAME.match(n)):
            try:
                await self.publish(f"media://{name}")
                added += 1
            except Exception as exc:  # noqa: BLE001  (one bad file mustn't stop the others)
                logger.error("couldn't publish media %s: %s", name, exc)
                failed += 1
        return MediaSyncResult(published=added, removed=removed, failed=failed)
