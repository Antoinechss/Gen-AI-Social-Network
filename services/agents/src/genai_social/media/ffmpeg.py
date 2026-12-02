"""Running ffmpeg and ffprobe for what code makes: overlays, maps, narration.

Never given a text that comes from a model on its command line: those go in files.
"""

import asyncio
import json
import math
import shutil
import subprocess
from collections.abc import Iterable
from pathlib import Path

from genai_social.agents.reasoning.context import StepFailed

TIMEOUT_S = 600
"""A map video renders in less than this, even on a small server."""
LOCAL_ONLY = ("-hide_banner", "-v", "error", "-protocol_whitelist", "file,pipe")
"""A file can't make ffmpeg open anything else."""


def _guarded(arguments: tuple[str, ...]) -> list[str]:
    """The arguments, with the protocol whitelist before every `-i`: it is an option of
    the input that follows, so one at the start would only cover the first."""
    guarded: list[str] = []
    for argument in arguments:
        if argument == "-i":
            guarded += ["-protocol_whitelist", "file,pipe"]
        guarded.append(argument)
    return guarded


def require() -> None:
    """Raises StepFailed if ffmpeg isn't installed."""
    missing = [tool for tool in ("ffmpeg", "ffprobe") if shutil.which(tool) is None]
    if missing:
        raise StepFailed(
            f"code-made media needs {' and '.join(missing)}: install ffmpeg"
        )


def run(*arguments: str, data: bytes | None = None) -> bytes:
    """ffmpeg with these arguments; `data` is sent to its standard input."""
    command = ("ffmpeg", "-y", "-hide_banner", "-v", "error", *_guarded(arguments))
    try:
        done = subprocess.run(
            command,
            input=data,
            capture_output=True,
            timeout=TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise StepFailed(f"ffmpeg failed: {type(exc).__name__}") from None
    if done.returncode:
        last = done.stderr.decode("utf-8", "replace").strip().splitlines()[-3:]
        raise StepFailed("ffmpeg failed: " + " | ".join(last))
    return done.stdout


def duration_s(path: Path) -> float:
    """Of a video or an audio file."""
    try:
        done = subprocess.run(
            (
                "ffprobe",
                *LOCAL_ONLY,
                "-of",
                "json",
                "-show_entries",
                "format=duration",
                f"file:{path}",
            ),
            capture_output=True,
            timeout=60,
            check=True,
        )
        value = float(json.loads(done.stdout)["format"]["duration"])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        raise StepFailed("a file isn't readable as audio or video") from None
    if not (math.isfinite(value) and value > 0):
        raise StepFailed("a file has no length")
    return value


def size(path: Path) -> tuple[int, int]:
    """Width and height of an image or a video."""
    try:
        done = subprocess.run(
            (
                "ffprobe",
                *LOCAL_ONLY,
                "-of",
                "json",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height",
                f"file:{path}",
            ),
            capture_output=True,
            timeout=60,
            check=True,
        )
        stream = json.loads(done.stdout)["streams"][0]
        width, height = int(stream["width"]), int(stream["height"])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError):
        raise StepFailed("a file isn't a readable image or video") from None
    if width <= 0 or height <= 0:
        raise StepFailed("a file has no size")
    return width, height


TEMPO = {"slow": 0.92, "medium": 1.0, "fast": 1.1}
"""A voice's speaking_pace, as the speed its recording is played at."""
SLACK_S = 0.05


def mux_narration(video: Path, audio: Path, pace: str, target: Path) -> None:
    """The video with the narration as its only sound. A video shorter than the
    narration holds its last frame; a longer one stays silent at the end."""
    tempo = TEMPO.get(pace, 1.0)
    spoken = duration_s(audio) / tempo
    extra = spoken - duration_s(video)
    graph = f"[1:a]atempo={tempo}[a]"
    arguments = ["-i", f"file:{video}", "-i", f"file:{audio}"]
    if extra > SLACK_S:
        graph = f"[0:v]tpad=stop_mode=clone:stop_duration={extra:.3f}[v];{graph}"
        video_options = ["-map", "[v]", "-c:v", "libx264", "-preset", "veryfast"]
        video_options += ["-crf", "18", "-pix_fmt", "yuv420p"]
    else:
        video_options = ["-map", "0:v", "-c:v", "copy"]
    arguments += ["-filter_complex", graph, *video_options, "-map", "[a]"]
    arguments += ["-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart"]
    run(*arguments, f"file:{target}")


async def run_async(*arguments: str, data: bytes | None = None) -> bytes:
    return await asyncio.to_thread(run, *arguments, data=data)


def encode_frames(
    frames: Iterable[bytes],
    size: tuple[int, int],
    fps: int,
    audio: Path | None,
    target: Path,
) -> None:
    """Encode raw RGB frames (one bytes object each) into an mp4, with `audio` if any.
    Frames are streamed: a whole video never sits in memory."""
    width, height = size
    command = [
        "ffmpeg", "-y", *LOCAL_ONLY,
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}",
        "-r", str(fps), "-i", "pipe:0",
    ]  # fmt: skip
    if audio is not None:
        # Padded with silence: the video decides how long it lasts.
        command += _guarded(("-i", f"file:{audio}"))
        command += ["-af", "apad", "-c:a", "aac", "-b:a", "128k", "-shortest"]
    command += [
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", f"file:{target}",
    ]  # fmt: skip
    try:
        process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stderr=subprocess.PIPE
        )
    except OSError as exc:
        raise StepFailed(f"ffmpeg can't start: {type(exc).__name__}") from None
    assert process.stdin is not None and process.stderr is not None
    try:
        for frame in frames:
            process.stdin.write(frame)
        process.stdin.close()
        error = (
            process.stderr.read().decode("utf-8", "replace").strip().splitlines()[-3:]
        )
        code = process.wait(timeout=TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired):
        process.kill()
        raise StepFailed("ffmpeg stopped while encoding frames") from None
    except BaseException:  # the frames failed: don't leave ffmpeg waiting for more
        process.kill()
        raise
    if code:
        raise StepFailed("ffmpeg failed: " + " | ".join(error))
