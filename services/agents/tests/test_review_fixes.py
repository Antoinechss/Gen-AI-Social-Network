"""Fixes from the security review of the faceless rendering work: one test each."""

import asyncio
import urllib.request
from typing import Any

import pytest
from pydantic import ValidationError

from genai_social.agents.reasoning.drafting_steps import source_line
from genai_social.agents.schemas.drafting import (
    MapVisual,
    SourcedNotes,
    SourceQuote,
    VisualSpec,
)
from genai_social.agents.schemas.maps import MapSpec, TownBoundary
from genai_social.agents.schemas.overlay import (
    MAX_LABELS,
    MAX_SOURCE_CHARS,
    Label,
    OverlayTemplate,
    OverlayText,
    fit_source_line,
)
from genai_social.media import ffmpeg, geo_fetch
from genai_social.media.code_media import CodeMapsMedia
from genai_social.media.geo import NaturalEarth, Shape
from genai_social.media.geo_fetch import ATTRIBUTION, MAX_POINTS
from genai_social.media.maps import MapPlanner, MapRenderer, Rendered
from tests.test_maps import FakeDetail

EARTH = NaturalEarth()


# --- Maps ---


def test_a_renderers_shapes_are_remembered_for_one_render_only() -> None:
    """Keyed by id(), a long-lived cache would hand a new render an old render's shapes."""
    renderer = MapRenderer(EARTH, FakeDetail())
    assert not hasattr(renderer, "_cache")
    first = asyncio.run(MapPlanner(EARTH, None).plan(MapSpec(regions=("France",)), 3))
    second = asyncio.run(MapPlanner(EARTH, None).plan(MapSpec(regions=("Brazil",)), 3))
    assert first.projections is not second.projections
    renderer._projected(first, first.fills[0].polygons)
    assert second.projections == {}
    assert len(first.projections) == len(first.fills[0].polygons)


def test_a_map_with_too_many_names_is_refused_before_anything_is_drawn() -> None:
    with pytest.raises(ValidationError, match="at most 6"):
        MapSpec(
            regions=("France", "Brazil", "Spain"),
            places=("Paris", "Lisbon", "Madrid", "Rome"),
        )
    MapSpec(regions=("France",) * 3, places=("Paris",) * 3)  # six is fine


def test_a_town_name_longer_than_a_label_is_refused() -> None:
    with pytest.raises(ValidationError):
        TownBoundary(name="x" * 41)


# --- Source lines ---


def notes(*hosts: str) -> SourcedNotes:
    return SourcedNotes(
        quotes=tuple(
            SourceQuote(quote="x" * 40, url=f"https://{h}/page") for h in hosts
        )
    )


def test_a_source_line_fits_in_what_an_overlay_allows() -> None:
    long = notes(
        "education.nationalgeographic.org",
        "earthobservatory.nasa.gov",
        "en.wikipedia.org",
    )
    line = source_line(long)
    assert line is not None and len(line) <= MAX_SOURCE_CHARS
    assert line.startswith("Source: education.nationalgeographic.org")
    OverlayText(source_line=line)  # valid


def test_domains_are_dropped_whole_from_the_end() -> None:
    assert fit_source_line("Source: a.org, b.org, c.org", 19) == "Source: a.org"
    assert (
        fit_source_line("Source: a.org, b.org, c.org", 100)
        == "Source: a.org, b.org, c.org"
    )
    assert fit_source_line("Source: " + "x" * 60 + ".org", 20) is None
    assert fit_source_line(None, 20) is None


def test_the_credit_and_a_long_source_line_both_fit() -> None:
    spec = OverlayText(source_line="Source: en.wikipedia.org, britannica.com, nasa.gov")
    assert len(spec.source_line or "") == 50
    from tests.test_code_media import spec as make_spec

    text, _ = CodeMapsMedia._overlay(
        make_spec(overlay=spec), Rendered((), ATTRIBUTION, {}), OverlayTemplate()
    )
    assert text.source_line is not None
    assert len(text.source_line) <= MAX_SOURCE_CHARS
    assert text.source_line.endswith(ATTRIBUTION)  # the credit is never dropped


def test_at_most_six_labels_are_drawn() -> None:
    from tests.test_code_media import spec as make_spec

    labels = tuple(Label(text=f"L{n}", x=0.5, y=0.5) for n in range(MAX_LABELS))
    text, _ = CodeMapsMedia._overlay(
        make_spec(overlay=OverlayText(labels=(Label(text="extra"),))),
        Rendered(labels, None, {}),
        OverlayTemplate(),
    )
    assert len(text.labels) == MAX_LABELS


# --- What a model may answer ---


@pytest.mark.parametrize("blank", ["", "   ", "\n"])
def test_a_blank_title_means_no_title_not_a_crash(blank: str) -> None:
    assert VisualSpec(prompt="p", overlay_title=blank).overlay_title is None
    assert (
        MapVisual(map=MapSpec(), description="d", overlay_title=blank).overlay_title
        is None
    )


def test_blank_labels_are_dropped_and_others_trimmed() -> None:
    visual = VisualSpec(prompt="p", overlay_labels=(" 9 g ", "", "  ", "per 100 g"))
    assert visual.overlay_labels == ("9 g", "per 100 g")


# --- Text positions ---


def test_labels_without_a_position_stack_instead_of_sharing_a_line() -> None:
    from genai_social.media.overlay import build

    template = OverlayTemplate(signature_text=None)
    text = OverlayText(
        labels=(Label(text="One"), Label(text="Two"), Label(text="Three"))
    )
    drawn = build(text, template, 720, 1280, video=False)
    ys = [int(t.y) for t in drawn.texts]
    assert len(set(ys)) == 3 and ys == sorted(ys)
    for (top, shown), (below, _) in zip(
        zip(ys, drawn.texts, strict=True),
        list(zip(ys, drawn.texts, strict=True))[1:],
        strict=False,
    ):
        assert top + shown.size <= below


# --- Fetching ---


def test_a_redirect_is_refused_not_followed() -> None:
    handler = geo_fetch._NoRedirects()
    request = urllib.request.Request("https://raw.githubusercontent.com/x")
    refused = handler.redirect_request(  # type: ignore[func-returns-value]
        request, None, 302, "Found", {}, "http://evil.example/"
    )
    assert refused is None


@pytest.mark.parametrize(
    "coordinate",
    [[float("nan"), 1.0], [float("inf"), 1.0], [500.0, 1.0], [1.0, 95.0]],
    ids=["nan", "infinite", "far east", "beyond the pole"],
)
def test_coordinates_that_are_not_on_the_globe_are_refused(
    coordinate: list[float],
) -> None:
    ring = [[0.0, 0.0], coordinate, [1.0, 1.0], [0.0, 0.0]]
    with pytest.raises(ValueError, match="globe"):
        geo_fetch._polygons({"type": "Polygon", "coordinates": [ring]})


def test_an_answer_with_too_many_points_is_refused() -> None:
    ring = [[0.0, 0.0]] * (MAX_POINTS + 1)
    with pytest.raises(ValueError, match="too many"):
        geo_fetch._polygons({"type": "Polygon", "coordinates": [ring]})


@pytest.mark.parametrize(
    "answer",
    [
        b'[{"category": "boundary", "osm_type": "relation", "geojson": {"type": "Polygon", "coordinates": [[[1]]]}}]',
        b'[{"category": "boundary", "osm_type": "relation", "geojson": 5}]',
        b'["not a dict"]',
        b"[" * 5000 + b"]" * 5000,
    ],
    ids=["short point", "not an object", "not a result", "deeply nested"],
)
def test_a_bad_answer_is_an_error_not_a_missing_town(answer: bytes) -> None:
    from genai_social.agents.reasoning.context import StepFailed

    with pytest.raises(StepFailed):
        geo_fetch.CachedDetail._pick(answer, "Anywhere")


def test_the_map_data_is_parsed_once_per_process() -> None:
    from genai_social.media.geo import natural_earth

    assert natural_earth() is natural_earth()
    assert isinstance(natural_earth().country("France"), Shape)


# --- ffmpeg ---


def test_the_protocol_whitelist_comes_before_every_input() -> None:
    arguments = ("-i", "file:a.mp4", "-i", "file:b.wav", "-map", "0:v", "out.mp4")
    guarded = ffmpeg._guarded(arguments)
    for index, argument in enumerate(guarded):
        if argument == "-i":
            assert guarded[index - 2 : index] == ["-protocol_whitelist", "file,pipe"]
    assert guarded.count("-protocol_whitelist") == 2


def test_ffmpeg_is_stopped_when_the_frames_fail(tmp_path: Any) -> None:
    from tests.render_helpers import needs_ffmpeg

    if needs_ffmpeg.args[0]:
        pytest.skip("ffmpeg isn't installed")

    def frames() -> Any:
        yield b"\x00" * (108 * 192 * 3)
        raise RuntimeError("the renderer broke")

    with pytest.raises(RuntimeError, match="broke"):
        ffmpeg.encode_frames(frames(), (108, 192), 5, None, tmp_path / "out.mp4")
