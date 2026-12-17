"""What a model looks at, made with ffmpeg: an image, or frames of a video."""

import asyncio
import json
import logging
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from uuid import UUID

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.reasoning.ports import MediaImage
from genai_social.media.raw_look import roughen_image, roughen_video

logger = logging.getLogger(__name__)

TOOLS = ("ffmpeg", "ffprobe")
MAX_SIDE = 1024
TIMEOUT_S = 60
LOCAL_ONLY = ("-v", "error", "-protocol_whitelist", "file,pipe")
"""A generated file can't make ffmpeg open anything else."""


class MissingTool(RuntimeError):
    """ffmpeg isn't installed."""


@dataclass(frozen=True)
class VideoInfo:
    width: int
    height: int
    duration_s: float
    has_audio: bool


@dataclass(frozen=True)
class FileInfo:
    """What ffprobe says about a persona's file."""

    format_name: str
    duration_s: float | None
    width: int | None
    height: int | None
    has_audio: bool


class Frames(Protocol):
    async def video_info(self, path: Path) -> VideoInfo: ...

    async def of_video(self, path: Path, count: int) -> tuple[MediaImage, ...]:
        """Exactly `count` frames, evenly spaced and in order."""
        ...

    async def of_image(self, path: Path, max_side: int = MAX_SIDE) -> MediaImage: ...

    async def still(self, video: Path, at_s: float, max_side: int) -> MediaImage:
        """One frame of a video."""
        ...

    async def image_size(self, path: Path) -> tuple[int, int]:
        """Width and height."""
        ...

    async def roughen(self, path: Path, video: bool, persona_id: UUID) -> None:
        """Put the raw phone-camera look on a generated file, in place (raw_look.py).
        If that fails, the file stays as the model made it."""
        ...


def _roughen(path: Path, video: bool, persona_id: UUID) -> None:
    try:
        if video:
            info = _video_info(path)
            roughen_video(path, persona_id, info.width, info.height)
        else:
            roughen_image(path, persona_id)
    except Exception:  # a finish, never a reason to lose media already paid for
        logger.warning("the raw look couldn't be applied", exc_info=True)


def _run(*command: str) -> bytes:
    try:
        return subprocess.run(
            command,
            check=True,
            capture_output=True,
            timeout=TIMEOUT_S,
            stdin=subprocess.DEVNULL,
        ).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        problem = f"{command[0]} failed: {type(exc).__name__}"
    # Media that can't be looked at must never be submitted unchecked.
    raise StepFailed(problem)


def _jpeg(path: Path, at_s: float | None, max_side: int = MAX_SIDE) -> MediaImage:
    seek = () if at_s is None else ("-ss", f"{at_s:.3f}")
    scale = (
        f"scale='min({max_side},iw)':'min({max_side},ih)'"
        ":force_original_aspect_ratio=decrease"
    )
    data = _run(
        "ffmpeg", *LOCAL_ONLY, *seek, "-i", f"file:{path}", "-frames:v", "1",
        "-vf", scale, "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "3", "pipe:1",
    )  # fmt: skip
    if not data:
        raise StepFailed("ffmpeg found no image in the media")
    return MediaImage("image/jpeg", data, max_side=max_side)


def square_jpeg(path: Path, side: int, *, from_top: bool = False) -> bytes:
    """A square of the image, scaled down to at most `side` and encoded again: nothing
    of the file but its pixels is kept. The center one, or with `from_top` the one at the
    top of a tall picture, where a standing character's head is (a centered square of a
    full-length look shows a torso). Raises StepFailed."""
    y = ":(iw-ow)/2:0" if from_top else ""
    crop = f"crop='min(iw,ih)':'min(iw,ih)'{y},scale='min({side},iw)':'min({side},ih)'"
    data = _run(
        "ffmpeg", *LOCAL_ONLY, "-i", f"file:{path}", "-frames:v", "1",
        "-vf", crop, "-map_metadata", "-1", "-f", "image2pipe", "-c:v", "mjpeg",
        "-q:v", "3", "pipe:1",
    )  # fmt: skip
    if not data:
        raise StepFailed("ffmpeg found no image in the file")
    return data


def whole_jpeg(path: Path, max_side: int) -> bytes:
    """The whole image (never cropped), scaled down so that neither side is above `max_side` and
    encoded again: nothing of the file but its pixels is kept. Raises StepFailed."""
    scale = (
        f"scale='min({max_side},iw)':'min({max_side},ih)'"
        ":force_original_aspect_ratio=decrease"
    )
    data = _run(
        "ffmpeg", *LOCAL_ONLY, "-i", f"file:{path}", "-frames:v", "1",
        "-vf", scale, "-map_metadata", "-1", "-f", "image2pipe", "-c:v", "mjpeg",
        "-q:v", "3", "pipe:1",
    )  # fmt: skip
    if not data:
        raise StepFailed("ffmpeg found no image in the file")
    return data


def _video_info(path: Path) -> VideoInfo:
    output = _run(
        "ffprobe", *LOCAL_ONLY, "-of", "json",
        "-show_entries", "stream=codec_type,width,height:format=duration",
        f"file:{path}",
    )  # fmt: skip
    try:
        data = json.loads(output)
        video = next(s for s in data["streams"] if s["codec_type"] == "video")
        return VideoInfo(
            width=int(video["width"]),
            height=int(video["height"]),
            duration_s=float(data["format"]["duration"]),
            has_audio=any(s["codec_type"] == "audio" for s in data["streams"]),
        )
    except (ValueError, KeyError, StopIteration, TypeError):
        pass
    raise StepFailed("the generated file isn't a readable video")


def file_info(path: Path) -> FileInfo:
    """Raises StepFailed if ffprobe can't read it."""
    output = _run(
        "ffprobe", *LOCAL_ONLY, "-of", "json",
        "-show_entries", "stream=codec_type,width,height:format=duration,format_name",
        f"file:{path}",
    )  # fmt: skip
    try:
        data = json.loads(output)
        streams = data["streams"]
        picture: dict[str, int] = next(
            (s for s in streams if s["codec_type"] == "video"), {}
        )
        duration = data["format"].get("duration")
        return FileInfo(
            format_name=str(data["format"]["format_name"]),
            duration_s=None if duration is None else float(duration),
            width=picture.get("width"),
            height=picture.get("height"),
            has_audio=any(s["codec_type"] == "audio" for s in streams),
        )
    except (ValueError, KeyError, TypeError):
        pass
    raise StepFailed("ffprobe can't describe this file")


def _of_video(path: Path, count: int) -> tuple[MediaImage, ...]:
    duration = _video_info(path).duration_s
    # In the middle of equal parts: the very first and last frames are often blank.
    times = ((n + 0.5) * duration / count for n in range(count))
    return tuple(_jpeg(path, at_s) for at_s in times)


def _image_size(path: Path) -> tuple[int, int]:
    output = _run(
        "ffprobe", *LOCAL_ONLY, "-of", "json", "-select_streams", "v:0",
        "-show_entries", "stream=width,height", f"file:{path}",
    )  # fmt: skip
    try:
        stream = json.loads(output)["streams"][0]
        return int(stream["width"]), int(stream["height"])
    except (ValueError, KeyError, IndexError, TypeError):
        pass
    raise StepFailed("the file isn't a readable image")


class FfmpegFrames:
    def __init__(self) -> None:
        missing = [tool for tool in TOOLS if shutil.which(tool) is None]
        if missing:
            raise MissingTool(
                f"real media needs {' and '.join(missing)}: install ffmpeg"
            )

    async def video_info(self, path: Path) -> VideoInfo:
        return await asyncio.to_thread(_video_info, path)

    async def of_video(self, path: Path, count: int) -> tuple[MediaImage, ...]:
        return await asyncio.to_thread(_of_video, path, count)

    async def of_image(self, path: Path, max_side: int = MAX_SIDE) -> MediaImage:
        return await asyncio.to_thread(_jpeg, path, None, max_side)

    async def still(self, video: Path, at_s: float, max_side: int) -> MediaImage:
        return await asyncio.to_thread(_jpeg, video, at_s, max_side)

    async def image_size(self, path: Path) -> tuple[int, int]:
        return await asyncio.to_thread(_image_size, path)

    async def roughen(self, path: Path, video: bool, persona_id: UUID) -> None:
        await asyncio.to_thread(_roughen, path, video, persona_id)
