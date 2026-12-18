"""The one encode of a published video, for phones (ADR 0057): H.264, at most 720 wide (portrait),
the slow preset, about CRF 24 with a 2.5 Mbps ceiling, AAC 128k, faststart. Kling's originals are
6 to 9 Mbps; this gives about 1.4 Mbps on our own clips at SSIM 0.98.

Free and local (ffmpeg). Blocking: callers run it in a thread.
"""

import os
import re
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from genai_social.music.audio import AudioError, probe_seconds, run_ffmpeg

DEFAULT_PATH = Path(__file__).resolve().parents[3] / "config" / "media.toml"


class EncodeSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    max_width_portrait: int = Field(gt=0)
    max_width_landscape: int = Field(gt=0)
    preset: str
    crf: int = Field(ge=0, le=51)
    maxrate_kbps: int = Field(gt=0)
    bufsize_kbps: int = Field(gt=0)
    audio_kbps: int = Field(gt=0)
    min_saving: float = Field(ge=0, lt=1)
    min_ssim: float = Field(ge=0, le=1)


def load_encode_settings(path: Path | None = None) -> EncodeSettings:
    path = path or Path(os.environ.get("GENAI_MEDIA_LIMITS", DEFAULT_PATH))
    with path.open("rb") as file:
        return EncodeSettings.model_validate(tomllib.load(file)["encode"])


@dataclass(frozen=True)
class Encoded:
    bytes_before: int
    bytes_after: int
    ssim: float | None
    seconds: float

    @property
    def saving(self) -> float:
        return 1 - self.bytes_after / max(self.bytes_before, 1)

    @property
    def mbps_before(self) -> float:
        return self.bytes_before * 8 / max(self.seconds, 1e-9) / 1e6

    @property
    def mbps_after(self) -> float:
        return self.bytes_after * 8 / max(self.seconds, 1e-9) / 1e6

    def worth_using(self, settings: EncodeSettings) -> bool:
        return self.saving >= settings.min_saving and (
            self.ssim is None or self.ssim >= settings.min_ssim
        )


def _dimensions(path: Path) -> tuple[int, int]:
    done = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height", "-of", "csv=p=0:s=x", str(path)],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    match = re.match(r"(\d+)x(\d+)", done.stdout.strip())
    if not match:
        raise AudioError(f"can't read the size of {path.name}")
    return int(match.group(1)), int(match.group(2))


def ssim(original: Path, encoded: Path) -> float | None:
    """How alike the pictures are (1 is identical), the encoded one scaled up to the original's
    size... compared at the encoded size, frame by frame. None if it can't be measured."""
    width, height = _dimensions(encoded)
    done = subprocess.run(
        ["ffmpeg", "-nostats", "-i", str(encoded), "-i", str(original), "-lavfi",
         f"[1:v]scale={width}:{height}:flags=bicubic[ref];[0:v][ref]ssim", "-f", "null", "-"],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    found = re.search(r"All:([\d.]+)", done.stderr)
    return float(found.group(1)) if found else None


def encode(source: Path, out: Path, settings: EncodeSettings) -> Encoded:
    """Encodes `source` to `out` (an .mp4 path) and measures it. Raises AudioError."""
    width, height = _dimensions(source)
    cap = (
        settings.max_width_landscape if width > height else settings.max_width_portrait
    )
    run_ffmpeg(
        "-i", source,
        "-vf", f"scale='min({cap},iw)':-2",
        "-c:v", "libx264", "-preset", settings.preset, "-crf", settings.crf,
        "-maxrate", f"{settings.maxrate_kbps}k", "-bufsize", f"{settings.bufsize_kbps}k",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", f"{settings.audio_kbps}k",
        "-movflags", "+faststart", "-f", "mp4", out,
    )  # fmt: skip
    return Encoded(
        bytes_before=source.stat().st_size,
        bytes_after=out.stat().st_size,
        ssim=ssim(source, out),
        seconds=probe_seconds(source),
    )
