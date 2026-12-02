"""On-screen text, drawn by code (ffmpeg) and never requested from a video model.

A persona's OverlayTemplate says where and how each kind of text looks. A post's
OverlayText says what it says. Video models draw text badly and invent words, so they are
told there is none (NO_TEXT) and code composites the real text afterwards
(docs/decisions/0021-overlays-in-code.md).
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

NO_TEXT = (
    "no text, letters, numbers, captions, logos or watermarks anywhere in the image"
)
"""In every prompt that generates a faceless persona's media: the text is added by code."""

Color = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]
Font = Literal["sans", "sans_bold", "serif", "mono"]
"""DejaVu families, which every image with ffmpeg has (fontconfig)."""


class TextSlot(BaseModel):
    """Where and how one kind of text looks."""

    model_config = ConfigDict(frozen=True)

    position: Literal["top", "middle", "bottom"] = Field(
        description="Vertical placement inside the safe margins."
    )
    align: Literal["left", "center"] = Field(
        default="center", description="Horizontal alignment."
    )
    font: Font = Field(default="sans_bold", description="Typeface family.")
    size_pct: float = Field(
        default=5.0,
        ge=1.5,
        le=12,
        description="Font size as a percentage of the frame's height.",
    )
    color: Color = Field(default="#FFFFFF", description="Text colour, #RRGGBB.")
    box_color: Color | None = Field(
        default=None,
        description="Colour of the semi-transparent box behind the text, if any.",
    )
    max_line_chars: int = Field(
        default=24, ge=8, le=48, description="Longer text wraps at about this width."
    )


class OverlayTemplate(BaseModel):
    """What a faceless persona's posts show on screen, and where. A slot set to null is
    never drawn. Without a template, the persona's posts have no overlay."""

    model_config = ConfigDict(frozen=True)

    title: TextSlot | None = Field(
        default=TextSlot(position="top", size_pct=4.4, box_color="#000000"),
        description="The post's title.",
    )
    label: TextSlot | None = Field(
        default=TextSlot(position="middle", size_pct=3.6, box_color="#000000"),
        description="Short labels, such as place names. Each label is one line.",
    )
    step_number: TextSlot | None = Field(
        default=TextSlot(
            position="bottom",
            align="left",
            size_pct=7,
            color="#FFD54A",
            box_color="#000000",
        ),
        description="The step shown while a step is explained: '1', '2', and so on.",
    )
    source_line: TextSlot | None = Field(
        default=TextSlot(
            position="bottom", font="sans", size_pct=2.6, max_line_chars=44
        ),
        description="'Source: example.org', from the sources the post was written from.",
    )
    signature_text: str | None = Field(
        default=None,
        max_length=40,
        description="Recurring mark in the corner, such as the account's name.",
    )
    signature_slot: TextSlot = Field(
        default=TextSlot(
            position="top",
            align="left",
            font="sans",
            size_pct=2.6,
            max_line_chars=40,
        ),
        description="Where and how signature_text looks.",
    )
    signature_image: str | None = Field(
        default=None,
        description="Recurring logo or mark: a PNG under assets/personas/<handle>/, "
        "drawn in the bottom right corner.",
    )
    margin_pct: float = Field(
        default=6,
        ge=2,
        le=15,
        description="Safe margin on every side, in % of the frame.",
    )


MAX_TITLE_CHARS = 60
MAX_LABEL_CHARS = 40
MAX_LABELS = 6
MAX_SOURCE_CHARS = 80
Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def fit_source_line(line: str | None, room: int) -> str | None:
    """The source line, with domains dropped from its end until it fits in `room`
    characters (None if not even the first does)."""
    if line is None:
        return None
    head, _, names = line.partition(": ")
    kept = names.split(", ")
    while kept:
        candidate = f"{head}: {', '.join(kept)}" if names else line
        if len(candidate) <= room:
            return candidate
        if len(kept) == 1:
            break
        kept.pop()
    return None


class Label(BaseModel):
    """One label. With a position, it appears there at `start_s`; without, in the label
    slot, stacked with the others."""

    model_config = ConfigDict(frozen=True)

    text: Words = Field(max_length=MAX_LABEL_CHARS, description="What it says.")
    x: float | None = Field(
        default=None, ge=0, le=1, description="Horizontal position, 0 (left) to 1."
    )
    y: float | None = Field(
        default=None, ge=0, le=1, description="Vertical position, 0 (top) to 1."
    )
    start_s: float = Field(default=0, ge=0, description="When it appears.")


class OverlayText(BaseModel):
    """What one post shows on screen. Set by code from the post's own words: it never
    adds a fact the caption or narration doesn't state."""

    model_config = ConfigDict(frozen=True)

    title: Words | None = Field(
        default=None, max_length=MAX_TITLE_CHARS, description="The post's title."
    )
    labels: tuple[Label, ...] = Field(
        default=(), max_length=MAX_LABELS, description="Short labels."
    )
    step: int | None = Field(
        default=None,
        ge=1,
        le=99,
        description="The step number, for step-by-step posts.",
    )
    source_line: Words | None = Field(
        default=None,
        max_length=MAX_SOURCE_CHARS,
        description="'Source: ...', set by code from the post's sources.",
    )
