"""On-screen text drawn by code: where it goes, how it fits, and that no word a model
wrote can change what ffmpeg does."""

import asyncio
import itertools
from pathlib import Path

import pytest

from genai_social.agents.schemas.overlay import (
    NO_TEXT,
    Label,
    OverlayTemplate,
    OverlayText,
    TextSlot,
)
from genai_social.media import ffmpeg, overlay
from genai_social.media.overlay import OverlayCompositor, build
from tests.render_helpers import (
    differs,
    frame,
    make_png,
    make_video,
    needs_ffmpeg,
    pixel,
    streams,
)

TEMPLATE = OverlayTemplate(signature_text="@nova · fact orbit")
WIDTH, HEIGHT = 720, 1280


def layout(text: OverlayText, template: OverlayTemplate = TEMPLATE, video: bool = True):  # type: ignore[no-untyped-def]
    return build(text, template, WIDTH, HEIGHT, video=video)


# --- Layout (no ffmpeg) ---


def test_nothing_is_drawn_that_the_post_or_template_does_not_have() -> None:
    assert layout(OverlayText(), OverlayTemplate(title=None)).texts == []
    only_title = layout(
        OverlayText(title="Hello"), OverlayTemplate(signature_text=None)
    )
    assert [t.lines for t in only_title.texts] == ["Hello"]
    muted = OverlayTemplate(title=None, label=None, step_number=None, source_line=None)
    drawn = layout(
        OverlayText(
            title="x", labels=(Label(text="y"),), step=2, source_line="Source: a.org"
        ),
        muted,
    )
    assert drawn.texts == []


def test_every_element_is_drawn_in_its_own_place() -> None:
    drawn = layout(
        OverlayText(
            title="Title",
            labels=(Label(text="A"),),
            step=3,
            source_line="Source: x.org",
        )
    )
    assert sorted(t.lines for t in drawn.texts) == sorted(
        ["Title", "@nova · fact orbit", "A", "3", "Source: x.org"]
    )
    ys = [int(t.y) for t in drawn.texts if t.y.isdigit()]
    assert len(set(ys)) == len(ys)  # none sits on another


def test_texts_stack_without_overlapping() -> None:
    drawn = layout(OverlayText(title="First line", source_line="Source: a.org", step=1))
    top = [t for t in drawn.texts if t.slot.position == "top"]
    bottom = [t for t in drawn.texts if t.slot.position == "bottom"]
    tops = sorted((int(t.y), t.size * len(t.lines.splitlines())) for t in top)
    for (y1, h1), (y2, _) in itertools.pairwise(tops):
        assert y1 + h1 <= y2
    assert all(int(t.y) + t.size <= HEIGHT for t in bottom)


def test_a_long_title_wraps_and_shrinks_to_stay_in_the_frame() -> None:
    title = "Why a Venus day is longer than its year, and why it matters"
    [drawn] = layout(
        OverlayText(title=title), OverlayTemplate(signature_text=None)
    ).texts
    lines = drawn.lines.splitlines()
    assert len(lines) > 1
    margin = round(min(WIDTH, HEIGHT) * 0.06)
    width = (
        max(len(line) for line in lines) * drawn.size * overlay.CHAR_WIDTH["sans_bold"]
    )
    assert width <= WIDTH - 2 * margin
    assert len(lines) * drawn.size * overlay.LINE_HEIGHT <= HEIGHT * 0.3


def test_a_word_longer_than_the_line_is_broken_not_overflowing() -> None:
    [drawn] = layout(
        OverlayText(title="W" * 50), OverlayTemplate(signature_text=None)
    ).texts
    assert all(len(line) < 50 for line in drawn.lines.splitlines())


def test_a_label_with_a_position_goes_there_and_only_appears_when_it_starts() -> None:
    drawn = layout(
        OverlayText(labels=(Label(text="Paris", x=0.3, y=0.4, start_s=1.5),))
    )
    [label] = [t for t in drawn.texts if t.lines == "Paris"]
    centre = (
        int(label.x) + len("Paris") * label.size * overlay.CHAR_WIDTH["sans_bold"] / 2
    )
    assert centre == pytest.approx(WIDTH * 0.3, abs=label.size)  # centred on its point
    assert int(label.y) < HEIGHT * 0.4  # above it
    assert label.enable == "gte(t,1.5)"
    image = layout(
        OverlayText(labels=(Label(text="Paris", x=0.3, y=0.4, start_s=1.5),)),
        video=False,
    )
    [still] = [t for t in image.texts if t.lines == "Paris"]
    assert still.enable is None  # a picture has no time


def test_labels_for_nearby_points_do_not_overlap() -> None:
    labels = tuple(
        Label(text=name, x=0.5, y=0.5, start_s=n)
        for n, name in enumerate(("Baarle-Hertog", "Baarle-Nassau", "Ulicoten"))
    )
    drawn = layout(OverlayText(labels=labels), OverlayTemplate(signature_text=None))
    boxes = [
        (int(t.y), int(t.y) + t.size * overlay.LINE_HEIGHT * len(t.lines.splitlines()))
        for t in drawn.texts
    ]
    for (top1, bottom1), (top2, bottom2) in zip(
        sorted(boxes), sorted(boxes)[1:], strict=False
    ):
        assert bottom1 <= top2, "two labels overlap"
    assert all(HEIGHT * 0.05 <= top and bottom <= HEIGHT for top, bottom in boxes)


def test_a_label_never_runs_off_the_frame() -> None:
    drawn = layout(OverlayText(labels=(Label(text="Reykjavik", x=0.99, y=0.99),)))
    [label] = [t for t in drawn.texts if t.lines == "Reykjavik"]
    width = len(label.lines) * label.size * overlay.CHAR_WIDTH["sans_bold"]
    assert int(label.x) + width <= WIDTH
    assert int(label.y) + label.size <= HEIGHT


# --- With ffmpeg ---


def draw(source: Path, text: OverlayText, template: OverlayTemplate = TEMPLATE) -> Path:
    target = source.with_name(f"drawn{source.suffix}")
    asyncio.run(OverlayCompositor().apply(source, target, text=text, template=template))
    return target


@needs_ffmpeg
def test_text_is_drawn_on_a_picture(tmp_path: Path) -> None:
    source = make_png(tmp_path / "in.png")
    drawn = draw(source, OverlayText(title="Hello", source_line="Source: a.org"))
    assert ffmpeg.size(drawn) == (72, 128)
    assert differs(frame(source), frame(drawn))


@needs_ffmpeg
def test_text_is_drawn_on_every_frame_of_a_video_and_the_sound_is_kept(
    tmp_path: Path,
) -> None:
    source = make_video(tmp_path / "in.mp4", seconds=2, audio=True)
    drawn = draw(source, OverlayText(title="Hello"))
    assert set(streams(drawn)) == {"video", "audio"}
    assert ffmpeg.duration_s(drawn) == pytest.approx(2.0, abs=0.2)
    for second in (0.1, 1.5):
        assert differs(frame(source, second), frame(drawn, second))


@needs_ffmpeg
def test_a_timed_label_is_not_there_before_its_time(tmp_path: Path) -> None:
    source = make_video(tmp_path / "in.mp4", seconds=2)
    template = OverlayTemplate(title=None, signature_text=None, source_line=None)
    text = OverlayText(labels=(Label(text="Late", x=0.5, y=0.5, start_s=1.2),))
    drawn = draw(source, text, template)
    assert not differs(frame(source, 0.3), frame(drawn, 0.3), share=0.0005)
    assert differs(frame(source, 1.7), frame(drawn, 1.7), share=0.0005)


@needs_ffmpeg
@pytest.mark.parametrize(
    "words",
    [
        "100% sure: it's 5' tall",
        "a:b,c;d[e]f",
        "'; drawtext=text=pwned",
        "${x} $(touch pwned) `id`",
        "\\n\\x00 line\nbreak",
        "Zoë – Αθήνα – 東京",
    ],
)
def test_no_word_can_change_what_ffmpeg_does(tmp_path: Path, words: str) -> None:
    source = make_png(tmp_path / "in.png")
    drawn = draw(source, OverlayText(title=words[:60]))
    assert ffmpeg.size(drawn) == (72, 128) and differs(frame(source), frame(drawn))
    assert not (tmp_path / "pwned").exists()


@needs_ffmpeg
def test_a_signature_image_is_drawn_in_the_corner(tmp_path: Path) -> None:
    source = make_png(tmp_path / "in.png", size="200x360")
    logo = tmp_path / "logo.png"
    from tests.render_helpers import ffmpeg as run_ffmpeg

    run_ffmpeg(
        "-f", "lavfi", "-i", "color=c=0xFF0000:size=40x40", "-frames:v", "1", str(logo)
    )
    target = tmp_path / "out.png"
    template = OverlayTemplate(title=None, signature_text=None, source_line=None)
    asyncio.run(
        OverlayCompositor().apply(
            source, target, text=OverlayText(), template=template, logo=logo
        )
    )
    data = frame(target)
    red = pixel(data, 200, 200 - 20 - 5, 360 - 20 - 5)
    assert red[0] > 200 and red[1] < 60  # the logo, bottom right
    far = pixel(data, 200, 5, 5)  # untouched, up to the colour conversion
    assert all(
        abs(a - b) <= 2
        for a, b in zip(far, pixel(frame(source), 200, 5, 5), strict=True)
    )


@needs_ffmpeg
def test_a_slot_set_to_null_is_never_drawn(tmp_path: Path) -> None:
    source = make_png(tmp_path / "in.png")
    template = OverlayTemplate(title=None, signature_text=None, source_line=None)
    drawn = draw(source, OverlayText(title="Hidden"), template)
    assert not differs(frame(source), frame(drawn), share=0.0001)


def test_the_no_text_instruction_says_so() -> None:
    assert NO_TEXT.startswith("no text") and "image" in NO_TEXT


def test_slot_colours_must_be_hex() -> None:
    with pytest.raises(ValueError):
        TextSlot(position="top", color="blue")
