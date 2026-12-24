"""Frames for a spawn run: ffmpeg's, without the raw phone-camera look (ADR 0034).

ADR 0033 puts that look on every file an agent generates, so that photos of people look
like photos. A cartoon is not a photo: the look would only dirty the style."""

from pathlib import Path
from uuid import UUID

from genai_social.agents.reasoning.ports import MediaImage
from genai_social.media.frames import Frames, VideoInfo


class CartoonFrames:
    def __init__(self, inner: Frames) -> None:
        self._inner = inner

    async def video_info(self, path: Path) -> VideoInfo:
        return await self._inner.video_info(path)

    async def of_video(self, path: Path, count: int) -> tuple[MediaImage, ...]:
        return await self._inner.of_video(path, count)

    async def of_image(self, path: Path, max_side: int = 1024) -> MediaImage:
        return await self._inner.of_image(path, max_side)

    async def still(self, video: Path, at_s: float, max_side: int) -> MediaImage:
        return await self._inner.still(video, at_s, max_side)

    async def silences(
        self, video: Path, noise_db: float, min_s: float
    ) -> tuple[tuple[float, float], ...]:
        return await self._inner.silences(video, noise_db, min_s)

    async def splice(
        self, video: Path, part: Path, start_s: float, end_s: float, out: Path
    ) -> None:
        await self._inner.splice(video, part, start_s, end_s, out)

    async def image_size(self, path: Path) -> tuple[int, int]:
        return await self._inner.image_size(path)

    async def roughen(self, path: Path, video: bool, persona_id: UUID) -> None:
        """Nothing: the file stays as the model made it."""
