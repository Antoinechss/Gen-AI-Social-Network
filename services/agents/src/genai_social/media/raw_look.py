"""The raw phone-camera look, put on generated media by code (ADR 0033): the image and
video models make polished pictures whatever the prompt says. Local and free.

Subtle, and deterministic: how strong it is comes from the genial, and the grain, crop
and tilt from the genial and the file, so making the same file again gives the same
result.
"""

import hashlib
import io
import random
import subprocess
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from PIL import Image, ImageChops, ImageEnhance, ImageFilter

VIDEO_TIMEOUT_S = 300
VIDEO_MAX_RATE = "6M"
"""So that grain can't make a 30 s video huge (about 23 MB at most)."""


@dataclass(frozen=True)
class RawLook:
    grain: int  # the most a pixel's brightness moves, of 255
    contrast: float
    saturation: float
    blur: float  # Gaussian radius in pixels
    tilt: float  # degrees
    crop: float  # share of each side cut off, after the tilt
    offset_x: float  # where the crop sits, 0 to 1
    offset_y: float
    jpeg_quality: int
    noise_seed: int


def look_for(persona_id: UUID, content: bytes) -> RawLook:
    """The genial's camera (grain, colour, softness, JPEG), and this shot's framing."""
    camera = random.Random(hashlib.sha256(persona_id.bytes).digest())
    shot = random.Random(hashlib.sha256(persona_id.bytes + content).digest())
    return RawLook(
        grain=camera.randint(7, 10),
        contrast=camera.uniform(0.90, 0.94),
        saturation=camera.uniform(0.84, 0.90),
        blur=camera.uniform(0.45, 0.65),
        jpeg_quality=camera.randint(76, 84),
        tilt=shot.choice((-1, 1)) * shot.uniform(0.4, 1.2),
        crop=shot.uniform(0.04, 0.06),  # more than the tilt's empty corners
        offset_x=shot.random(),
        offset_y=shot.random(),
        noise_seed=shot.randrange(1, 2**31),
    )


def roughen_image(path: Path, persona_id: UUID) -> None:
    """In place, keeping the file's format and size."""
    content = path.read_bytes()
    look = look_for(persona_id, content)
    with Image.open(io.BytesIO(content)) as source:
        kind = source.format or "PNG"
        image = source.convert("RGB")
    width, height = image.size
    image = image.rotate(look.tilt, resample=Image.Resampling.BICUBIC)
    left = round(width * look.crop * look.offset_x)
    top = round(height * look.crop * look.offset_y)
    # At least half the cut on each side, so the tilt's empty corners are gone.
    left = max(left, round(width * look.crop * 0.3))
    top = max(top, round(height * look.crop * 0.3))
    box = (
        left,
        top,
        left + round(width * (1 - look.crop)),
        top + round(height * (1 - look.crop)),
    )
    image = image.crop(box).resize((width, height), Image.Resampling.BICUBIC)
    image = ImageEnhance.Contrast(image).enhance(look.contrast)
    image = ImageEnhance.Color(image).enhance(look.saturation)
    image = image.filter(ImageFilter.GaussianBlur(look.blur))
    noise = Image.frombytes(
        "L", image.size, random.Random(look.noise_seed).randbytes(width * height)
    ).point([round(v * 2 * look.grain / 255) for v in range(256)])
    image = ImageChops.add(image, Image.merge("RGB", (noise,) * 3), offset=-look.grain)
    recompressed = io.BytesIO()
    image.save(recompressed, "JPEG", quality=look.jpeg_quality)
    with Image.open(recompressed) as again:
        again.convert("RGB").save(path, kind)


def video_filters(look: RawLook, width: int, height: int) -> str:
    """The same idea for ffmpeg: tilt, crop, flatter colour, softness and moving grain."""
    cropped_w = f"iw*{1 - look.crop:.4f}"
    cropped_h = f"ih*{1 - look.crop:.4f}"
    x = f"(iw-ow)*{0.3 + 0.4 * look.offset_x:.3f}"
    y = f"(ih-oh)*{0.3 + 0.4 * look.offset_y:.3f}"
    return ",".join(
        (
            f"rotate={look.tilt:.3f}*PI/180",
            f"crop={cropped_w}:{cropped_h}:{x}:{y}",
            f"scale={width}:{height}",
            f"eq=contrast={look.contrast:.3f}:saturation={look.saturation:.3f}",
            f"gblur=sigma={look.blur:.2f}",
            f"noise=alls={look.grain}:allf=t+u:all_seed={look.noise_seed}",
            "format=yuv420p",
        )
    )


def roughen_video(path: Path, persona_id: UUID, width: int, height: int) -> None:
    """In place, as an MP4 with its sound untouched. Raises OSError or
    subprocess.SubprocessError, leaving the file as it was."""
    with path.open("rb") as file:
        look = look_for(persona_id, file.read(1_000_000))
    made = path.with_name(path.name + ".raw.mp4")
    try:
        subprocess.run(
            (
                "ffmpeg", "-v", "error", "-protocol_whitelist", "file,pipe", "-y",
                "-i", f"file:{path}", "-vf", video_filters(look, width, height),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-maxrate", VIDEO_MAX_RATE, "-bufsize", "12M", "-c:a", "copy",
                "-movflags", "+faststart", f"file:{made}",
            ),
            check=True,
            capture_output=True,
            timeout=VIDEO_TIMEOUT_S,
            stdin=subprocess.DEVNULL,
        )  # fmt: skip
        made.replace(path)
    finally:
        made.unlink(missing_ok=True)
