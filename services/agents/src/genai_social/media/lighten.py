"""The last step of a video (ADR 0057): encoded once for phones, after the music mix.

`VideoLighter.lighten(uri)` returns the URI of the encoded file, or `uri` itself when the encode
fails or isn't worth it: a video is never lost to its encode. The original stays in the private
bucket (nothing deletes it; only a published file is ever copied to the public one), and a
retried run gets the same encoded file again.
"""

import asyncio
import logging
from typing import Protocol
from uuid import uuid4

from genai_social.db.video_encodes import EncodeRecord
from genai_social.media import encode
from genai_social.media.storage import MediaStorage
from genai_social.music.audio import AudioError

logger = logging.getLogger(__name__)


class EncodeStore(Protocol):
    async def encoded_of(self, original_uri: str) -> str | None: ...

    async def add(self, record: EncodeRecord) -> None: ...


class VideoLighter:
    def __init__(
        self,
        storage: MediaStorage,
        store: EncodeStore,
        settings: encode.EncodeSettings | None = None,
    ) -> None:
        self._storage = storage
        self._store = store
        self._settings = settings or encode.load_encode_settings()

    async def lighten(self, uri: str) -> str:
        try:
            return await self._lighten(uri)
        except Exception as exc:  # noqa: BLE001  (a video never fails its encode)
            logger.warning(
                "the video was not encoded (%s): %s", type(exc).__name__, exc
            )
            return uri

    async def _lighten(self, uri: str) -> str:
        if (done := await self._store.encoded_of(uri)) is not None:
            return done
        source = await asyncio.to_thread(self._storage.path, uri)
        with self._storage.incoming() as out:
            try:
                result = await asyncio.to_thread(
                    encode.encode, source, out, self._settings
                )
            except AudioError as exc:
                logger.warning("the video was not encoded: %s", exc)
                return uri
            if not result.worth_using(self._settings):
                logger.info(
                    "the encode isn't used: %.0f%% smaller, SSIM %s",
                    result.saving * 100,
                    result.ssim,
                )
                return uri
            new = await asyncio.to_thread(self._storage.save, out, f"{uuid4()}.mp4")
        await self._store.add(
            EncodeRecord(uri, new, result.bytes_before, result.bytes_after, result.ssim)
        )
        logger.info(
            "video encoded: %.1f -> %.1f Mbps (%.0f%% smaller, SSIM %s)",
            result.mbps_before, result.mbps_after, result.saving * 100, result.ssim,
        )  # fmt: skip
        return new


class Lighten(Protocol):
    async def lighten(self, uri: str) -> str: ...
