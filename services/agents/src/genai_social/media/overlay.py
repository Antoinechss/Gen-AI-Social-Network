"""Drawing a post's on-screen text with ffmpeg, from the persona's overlay template.

The text comes from the post's own words and is written to files, never put on a command
line or in a filter, so no character in it can change what ffmpeg does.
"""

import asyncio
import tempfile
import textwrap
from dataclasses import dataclass
from pathlib import Path

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.schemas.overlay import (
    Label,
    OverlayTemplate,
    OverlayText,
    TextSlot,
)
from genai_social.media import ffmpeg
from genai_social.media.storage import extension_of

FONTS = {
    "sans": "DejaVu Sans",
    "sans_bold": "DejaVu Sans\\:style=Bold",  # the colon is escaped for the filter
    "serif": "DejaVu Serif",
    "mono": "DejaVu Sans Mono",
}
LINE_HEIGHT = 1.3
CHAR_WIDTH = {"sans": 0.56, "sans_bold": 0.62, "serif": 0.56, "mono": 0.62}
"""About how wide a character of ordinary text is, as a share of the font size."""
LABEL_GAP = 10
"""Pixels kept between two labels."""
MAX_BLOCK_PCT = 28
"""A text never takes more than this share of the frame's height."""
SHRINK = 0.9
MIN_SIZE_PCT = 1.6
BOX_OPACITY = 0.55
LOGO_HEIGHT_PCT = 7


@dataclass(frozen=True)
class _Text:
    """One drawtext: its words, its look and its place."""

    lines: str
    slot: TextSlot
    size: int
    """Font size in pixels, after fitting."""
    x: str
    y: str
    enable: str | None = None


def _hex(color: str) -> str:
    return f"0x{color.removeprefix('#').upper()}"


def _fit(text: str, slot: TextSlot, width: int, height: int) -> tuple[list[str], int]:
    """The lines and the font size that fit in `width`: wrapped at the slot's width, and
    smaller if that isn't enough, so a long title never runs off the frame."""
    size = round(height * slot.size_pct / 100)
    smallest = max(8, round(height * MIN_SIZE_PCT / 100))
    while True:
        fits = max(4, int(width / (size * CHAR_WIDTH[slot.font])))
        lines = textwrap.wrap(
            text, min(slot.max_line_chars, fits), break_long_words=True
        )
        lines = lines or [text]
        tall = len(lines) * size * LINE_HEIGHT > height * MAX_BLOCK_PCT / 100
        if (not tall and max(map(len, lines)) <= fits) or size <= smallest:
            return lines, size
        size = max(smallest, round(size * SHRINK))


class _Layout:
    """Where each text goes: top ones stack downwards, bottom ones upwards."""

    def __init__(self, width: int, height: int, margin_pct: float) -> None:
        self.width, self.height = width, height
        self.margin = round(min(width, height) * margin_pct / 100)
        self.top = self.margin
        self.bottom = height - self.margin
        self.middle: int | None = None
        """Where the next text in the middle goes: they stack downwards from the centre."""
        self.texts: list[_Text] = []
        self.files: list[str] = []
        self.placed: list[tuple[float, float, float, float]] = []
        """Where positioned labels are (left, right, top, bottom), so they don't overlap."""

    @property
    def usable(self) -> int:
        return self.width - 2 * self.margin

    def _x(self, slot: TextSlot) -> str:
        if slot.align == "left":
            return str(self.margin)
        return "(w-text_w)/2"

    def add(self, text: str, slot: TextSlot, *, enable: str | None = None) -> None:
        lines, size = _fit(text, slot, self.usable, self.height)
        block = round(size * LINE_HEIGHT * len(lines))
        if slot.position == "top":
            y = self.top
            self.top += block + round(size * 0.4)
        elif slot.position == "bottom":
            self.bottom -= block
            y = self.bottom
            self.bottom -= round(size * 0.4)
        else:
            y = (
                self.middle
                if self.middle is not None
                else round(self.height / 2 - block / 2)
            )
            self.middle = y + block + round(size * 0.4)
        self.texts.append(
            _Text("\n".join(lines), slot, size, self._x(slot), str(y), enable)
        )

    def add_label(self, label: Label, slot: TextSlot, *, video: bool) -> None:
        """A label with a position goes there, above its point; the others stack."""
        enable = f"gte(t,{label.start_s:g})" if video and label.start_s else None
        if label.x is None or label.y is None:
            self.add(label.text, slot, enable=enable)
            return
        lines, size = _fit(label.text, slot, round(self.usable * 0.6), self.height)
        margin = self.margin
        block = size * LINE_HEIGHT * len(lines)
        width = max(map(len, lines)) * size * CHAR_WIDTH[slot.font] + size * 0.6
        left = min(
            self.width - margin - width, max(margin, self.width * label.x - width / 2)
        )
        top = self.height * label.y - block - size * 0.7
        top = self._clear_of_other_labels(left, width, top, block)
        y = f"{round(top)}"
        x = f"{round(left + size * 0.3)}"
        self.placed.append((left, left + width, top, top + block))
        self.texts.append(_Text("\n".join(lines), slot, size, x, y, enable))

    def _clear_of_other_labels(
        self, left: float, width: float, top: float, block: float
    ) -> float:
        """Moves a label up or down, a step at a time, until it overlaps no other label
        and stays between the texts at the top and the bottom."""
        low, high = self.top, self.bottom - block
        step = block + LABEL_GAP
        for attempt in range(8):
            shift = ((attempt + 1) // 2) * step * (1 if attempt % 2 else -1)
            candidate = min(high, max(low, top + shift))
            if not any(
                left < r
                and left + width > l
                and candidate < b
                and candidate + block > t
                for l, r, t, b in self.placed
            ):
                return candidate
        return min(high, max(low, top))


def build(
    text: OverlayText,
    template: OverlayTemplate,
    width: int,
    height: int,
    *,
    video: bool,
) -> _Layout:
    layout = _Layout(width, height, template.margin_pct)
    if text.title and template.title:
        layout.add(text.title, template.title)
    if template.signature_text:
        layout.add(template.signature_text, template.signature_slot)
    if text.step is not None and template.step_number:
        layout.add(str(text.step), template.step_number)
    if text.source_line and template.source_line:
        layout.add(text.source_line, template.source_line)
    # Last, so that labels know what is left of the frame.
    if template.label:
        for label in text.labels:
            layout.add_label(label, template.label, video=video)
    return layout


def _drawtext(item: _Text, file: Path) -> str:
    slot, size = item.slot, item.size
    options = [
        f"textfile='{file}'",
        "expansion=none",  # a % in the words is just a %
        f"font='{FONTS[slot.font]}'",
        f"fontsize={size}",
        f"fontcolor={_hex(slot.color)}",
        f"line_spacing={round(size * (LINE_HEIGHT - 1))}",
        f"x='{item.x}'",  # quoted: expressions have commas
        f"y='{item.y}'",
        "shadowx=2",
        "shadowy=2",
        "shadowcolor=0x000000@0.6",
    ]
    if slot.box_color:
        options += [
            "box=1",
            f"boxcolor={_hex(slot.box_color)}@{BOX_OPACITY}",
            f"boxborderw={round(size * 0.3)}",
        ]
    if item.enable:
        options.append(f"enable='{item.enable}'")
    return "drawtext=" + ":".join(options)


IMAGE_CODECS = {"png": ["png"], "jpg": ["mjpeg", "-q:v", "2"], "webp": ["libwebp"]}
"""The encoder of each kind of picture, so that one comes back as it went in."""


def _compose(
    source: Path, target: Path, layout: _Layout, logo: Path | None, kind: str
) -> None:
    """Writes the text files next to the target, then draws them."""
    with tempfile.TemporaryDirectory(prefix="overlay-") as folder:
        filters = []
        for number, item in enumerate(layout.texts):
            file = Path(folder) / f"{number}.txt"
            file.write_text(item.lines, "utf-8")
            filters.append(_drawtext(item, file))
        chain = ",".join(filters) or "null"
        arguments = ["-i", f"file:{source}"]
        if logo is not None:
            arguments += ["-i", f"file:{logo}"]
            scale = f"scale=-1:{round(layout.height * LOGO_HEIGHT_PCT / 100)}"
            graph = (
                f"[0:v]{chain}[text];[1:v]{scale}[logo];"
                f"[text][logo]overlay=W-w-{layout.margin}:H-h-{layout.margin}[out]"
            )
        else:
            graph = f"[0:v]{chain}[out]"
        arguments += ["-filter_complex", graph, "-map", "[out]"]
        # The format is named, not guessed from the file's name: where it goes may have
        # none (our storage writes to a temporary file).
        if kind == "mp4":
            arguments += [
                "-map", "0:a?", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "copy",
                "-movflags", "+faststart", "-f", "mp4",
            ]  # fmt: skip
        else:
            codec, *options = IMAGE_CODECS[kind]
            arguments += ["-frames:v", "1", "-c:v", codec, *options, "-f", "image2"]
        ffmpeg.run(*arguments, f"file:{target}")


class OverlayCompositor:
    async def apply(
        self,
        source: Path,
        target: Path,
        *,
        text: OverlayText,
        template: OverlayTemplate,
        logo: Path | None = None,
    ) -> None:
        """Draw `text` on the image or video `source`, into `target`: the same kind of
        file, by its content (not its name)."""
        kind = await asyncio.to_thread(extension_of, source)
        if kind not in ("mp4", *IMAGE_CODECS):
            raise StepFailed("only a video or a picture can have an overlay")
        width, height = await asyncio.to_thread(ffmpeg.size, source)
        layout = build(text, template, width, height, video=kind == "mp4")
        await asyncio.to_thread(_compose, source, target, layout, logo, kind)
