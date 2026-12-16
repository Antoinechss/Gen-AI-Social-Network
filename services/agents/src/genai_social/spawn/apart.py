"""How far apart two pictures are, for the angle check (config/spawn.toml `[angle_check]`).

The pictures are shrunk to 32 x 32 in grey and compared pixel by pixel: 0 is the same picture, 100 is
black against white. It sees a COPY (the edit model keeps its reference almost unchanged: 0.5 to
0.6 on Elias's real copies) and not much more: a backdrop shared by two different poses keeps the
number low (a real back view was 7.4 to 7.7), so the floor is low and it can't rank pictures that
are not copies."""

from pathlib import Path

from PIL import Image

SIDE = 32


def _grey(path: Path) -> list[int]:
    with Image.open(path) as image:
        return list(image.convert("L").resize((SIDE, SIDE)).tobytes())


def apart(first: Path, second: Path) -> float:
    a, b = _grey(first), _grey(second)
    return round(
        100 * sum(abs(x - y) for x, y in zip(a, b, strict=True)) / (255 * len(a)), 1
    )
