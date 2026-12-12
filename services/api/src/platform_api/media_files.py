"""Our copies of generated media, which services/agents writes and posts point to with
media://<name>. This module's MediaFiles is the local storage that tests use: with
object storage, services/agents records what a file is in platform.public_media.

This service only reads the local folder. What the contract needs and isn't stored (size,
length, a video's still image) is worked out with ffprobe and ffmpeg, and the still
images are kept in a folder of our own.
"""

import asyncio
import json
import logging
import math
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

logger = logging.getLogger(__name__)

# The same names as services/agents' media/storage.py. Nothing else is ever opened, so
# a name can't point outside the folder, or at a persona's files.
SCHEME = "media://"
CONTENT_TYPES = {
    "mp4": "video/mp4",
    "png": "image/png",
    "jpg": "image/jpeg",
    "webp": "image/webp",
    "mp3": "audio/mpeg",  # a spawn's voice samples: never a post's
    "wav": "audio/wav",
}
NAME = re.compile(rf"[0-9a-f-]{{36}}\.(?:{'|'.join(CONTENT_TYPES)})")

AspectRatio = Literal["1:1", "4:5", "9:16", "16:9"]
ASPECT_RATIOS: dict[AspectRatio, float] = {
    "1:1": 1,
    "4:5": 4 / 5,
    "9:16": 9 / 16,
    "16:9": 16 / 9,
}

TOOLS = ("ffmpeg", "ffprobe")
TIMEOUT_S = 30
LOCAL_ONLY = ("-v", "error", "-protocol_whitelist", "file,pipe")
"""A media file can't make ffmpeg open anything else."""
THUMBNAIL_AT_S = 0.5
"""Close to the start, as it shows while the video loads, but past a blank frame."""
THUMBNAIL_MAX_SIDE = 1280


def is_media_name(name: str) -> bool:
    return NAME.fullmatch(name) is not None


def media_name(uri: str) -> str | None:
    """The name in one of our URIs; None for any other (such as fake://...)."""
    name = uri.removeprefix(SCHEME)
    return name if name != uri and is_media_name(name) else None


def content_type(name: str) -> str:
    return CONTENT_TYPES[name.rsplit(".", 1)[-1]]


def closest_aspect_ratio(width: int, height: int) -> AspectRatio:
    """The contract only has these. Compared as ratios, so wide and tall are alike."""
    ratio = math.log(width / height)
    return min(ASPECT_RATIOS, key=lambda a: abs(math.log(ASPECT_RATIOS[a]) - ratio))


@dataclass(frozen=True)
class MediaFile:
    name: str
    type: Literal["image", "video"]
    duration_s: float | None
    """None for images."""
    aspect_ratio: AspectRatio
    width: int | None = None
    height: int | None = None
    """In pixels; None if not recorded."""


class _Unreadable(Exception):
    pass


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
        raise _Unreadable(f"{command[0]} failed: {type(exc).__name__}") from None


def _probe(path: Path) -> MediaFile:
    output = _run(
        "ffprobe", *LOCAL_ONLY, "-of", "json", "-select_streams", "v:0",
        "-show_entries", "stream=width,height:format=duration", f"file:{path}",
    )  # fmt: skip
    video = path.suffix == ".mp4"
    try:
        data = json.loads(output)
        stream = data["streams"][0]
        width, height = int(stream["width"]), int(stream["height"])
        duration = float(data["format"]["duration"]) if video else None
        if width <= 0 or height <= 0:
            raise _Unreadable("it has no size")
        if duration is not None and not (math.isfinite(duration) and duration > 0):
            raise _Unreadable("it has no length")
    except (ValueError, KeyError, IndexError, TypeError):
        raise _Unreadable("it isn't readable media") from None
    return MediaFile(
        name=path.name,
        type="video" if video else "image",
        duration_s=None if duration is None else round(duration, 3),
        aspect_ratio=closest_aspect_ratio(width, height),
        width=width,
        height=height,
    )


def _extract_thumbnail(video: Path, at_s: float, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    scale = (
        f"scale='min({THUMBNAIL_MAX_SIDE},iw)':'min({THUMBNAIL_MAX_SIDE},ih)'"
        ":force_original_aspect_ratio=decrease"
    )
    # Written beside the target and renamed, so a half-written file is never served.
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        incoming = Path(folder) / "thumbnail.jpg"
        _run(
            "ffmpeg", *LOCAL_ONLY, "-ss", f"{at_s:.3f}", "-i", f"file:{video}",
            "-frames:v", "1", "-vf", scale, "-c:v", "mjpeg", "-q:v", "3",
            f"file:{incoming}",
        )  # fmt: skip
        if not incoming.is_file() or not incoming.stat().st_size:
            raise _Unreadable("ffmpeg found no image in it")
        incoming.replace(target)


class MediaFiles:
    def __init__(self, folder: Path, thumbnails: Path) -> None:
        self._folder = folder
        self._thumbnails = thumbnails
        # By name, size and modification time, so a replaced file is read again.
        self._known: dict[tuple[str, int, int], MediaFile] = {}
        missing = [tool for tool in TOOLS if shutil.which(tool) is None]
        if missing:
            logger.warning(
                "%s not found: posts show placeholders instead of their media. "
                "Install ffmpeg.",
                " and ".join(missing),
            )

    def path(self, name: str) -> Path | None:
        """The file with this name, if it's one of ours and inside our folder."""
        if not is_media_name(name):
            return None
        try:
            folder = self._folder.resolve(strict=True)
            path = (folder / name).resolve(strict=True)
        except OSError:
            return None
        # A symlink could lead anywhere.
        return path if path == folder / name and path.is_file() else None

    def thumbnail_path(self, name: str) -> Path:
        """Where a video's still image is kept. describe() makes it."""
        return self._thumbnails / f"{name}.jpg"

    async def describe(self, name: str) -> MediaFile | None:
        """What this file is, with a video's still image ready. None if it's missing
        or can't be read: the post then shows a placeholder."""
        return await asyncio.to_thread(self._describe, name)

    def _describe(self, name: str) -> MediaFile | None:
        path = self.path(name)
        if path is None:
            logger.warning("no media file named %r", name)
            return None
        try:
            stat = path.stat()
            key = (name, stat.st_size, stat.st_mtime_ns)
            file = self._known.get(key) or _probe(path)
            if file.duration_s is not None:
                thumbnail = self.thumbnail_path(name)
                if not thumbnail.is_file() or key not in self._known:
                    at_s = min(THUMBNAIL_AT_S, file.duration_s / 2)
                    _extract_thumbnail(path, at_s, thumbnail)
        except (OSError, _Unreadable) as exc:
            logger.warning("can't use media file %r: %s", name, exc)
            return None
        self._known[key] = file
        return file
