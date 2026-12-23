"""What a model looks at, made with ffmpeg: an image, or frames of a video."""

import asyncio
import json
import logging
import re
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

    async def silences(
        self, video: Path, noise_db: float, min_s: float
    ) -> tuple[tuple[float, float], ...]:
        """The stretches of the video's sound under `noise_db`, at least `min_s` long, as
        (start, end) in seconds. A video with no sound is one stretch."""
        ...

    async def splice(
        self, video: Path, part: Path, start_s: float, end_s: float, out: Path
    ) -> None:
        """`video` with its seconds from `start_s` to `end_s` replaced by the start of
        `part`, picture and sound, written to `out` (ADR 0079). Raises StepFailed."""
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


QUIET = re.compile(r"silence_(start|end): (-?[0-9.]+)")
SPLICE_TIMEOUT_S = 180
SPLICE_FPS = 24
"""Kling's: every part is set to it, so that the cuts are frame-exact."""
SPLICE_AUDIO = "aresample=48000,aformat=channel_layouts=stereo"


def quiet_stretches(log: str, duration_s: float) -> tuple[tuple[float, float], ...]:
    """The stretches in ffmpeg's silencedetect lines. One still open at the end of the file
    runs to its end."""
    found: list[tuple[float, float]] = []
    start: float | None = None
    for kind, value in QUIET.findall(log):
        at = min(max(0.0, float(value)), duration_s)
        if kind == "start":
            start = at
        elif start is not None:
            found.append((start, at))
            start = None
    if start is not None:
        found.append((start, duration_s))
    return tuple(found)


def _silences(
    path: Path, noise_db: float, min_s: float
) -> tuple[tuple[float, float], ...]:
    info = _video_info(path)
    if not info.has_audio:
        return ((0.0, info.duration_s),)
    try:
        done = subprocess.run(
            (
                "ffmpeg", "-hide_banner", "-nostats", "-v", "info",
                "-protocol_whitelist", "file,pipe", "-i", f"file:{path}", "-vn",
                "-af", f"silencedetect=noise={noise_db:g}dB:d={min_s:g}", "-f", "null", "-",
            ),
            check=True,
            capture_output=True,
            timeout=TIMEOUT_S,
            stdin=subprocess.DEVNULL,
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError) as exc:
        raise StepFailed(f"ffmpeg couldn't listen to the video: {type(exc).__name__}")
    return quiet_stretches(done.stderr.decode(errors="replace"), info.duration_s)


def splice_graph(
    duration_s: float, start_s: float, end_s: float, width: int, height: int
) -> str:
    """The ffmpeg filter graph of `_splice`: the clip before the shot, the new shot cut
    to the old one's length and framed like the clip, then the clip after it."""
    length = end_s - start_s
    picture = f"setpts=PTS-STARTPTS,fps={SPLICE_FPS},setsar=1"
    sound = f"asetpts=PTS-STARTPTS,{SPLICE_AUDIO}"
    framed = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height}"
    )
    parts = []
    if start_s > 0:
        parts.append(
            (f"[0:v]trim=0:{start_s:g},{picture}", f"[0:a]atrim=0:{start_s:g},{sound}")
        )
    parts.append(
        (
            f"[1:v]trim=0:{length:g},{picture},{framed}",
            f"[1:a]atrim=0:{length:g},{sound},apad=whole_dur={length:g}",
        )
    )
    if end_s < duration_s:
        parts.append(
            (
                f"[0:v]trim=start={end_s:g},{picture}",
                f"[0:a]atrim=start={end_s:g},{sound}",
            )
        )
    chains, inputs = [], ""
    for number, (video, audio) in enumerate(parts):
        chains += [f"{video}[v{number}]", f"{audio}[a{number}]"]
        inputs += f"[v{number}][a{number}]"
    return ";".join([*chains, f"{inputs}concat=n={len(parts)}:v=1:a=1[v][a]"])


def _splice(video: Path, part: Path, start_s: float, end_s: float, out: Path) -> None:
    info = _video_info(video)
    if not 0 <= start_s < end_s <= info.duration_s + 0.05:
        raise StepFailed(f"no shot from {start_s:g} to {end_s:g} s in the video")
    graph = splice_graph(
        info.duration_s, start_s, min(end_s, info.duration_s), info.width, info.height
    )
    try:
        subprocess.run(
            (
                "ffmpeg", "-v", "error", "-protocol_whitelist", "file,pipe", "-y",
                "-i", f"file:{video}", "-i", f"file:{part}", "-filter_complex", graph,
                "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "20", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
                "-f", "mp4", f"file:{out}",
            ),
            check=True,
            capture_output=True,
            timeout=SPLICE_TIMEOUT_S,
            stdin=subprocess.DEVNULL,
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError) as exc:
        raise StepFailed(f"ffmpeg couldn't splice the shot in: {type(exc).__name__}")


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

    async def silences(
        self, video: Path, noise_db: float, min_s: float
    ) -> tuple[tuple[float, float], ...]:
        return await asyncio.to_thread(_silences, video, noise_db, min_s)

    async def splice(
        self, video: Path, part: Path, start_s: float, end_s: float, out: Path
    ) -> None:
        await asyncio.to_thread(_splice, video, part, start_s, end_s, out)
