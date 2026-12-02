"""Maps drawn in code: easing, the camera, what each scene plans, and real (tiny)
renders. Renders use a small frame and a low frame rate so that they stay quick; the
look at full size is judged from the samples in the pull request."""

import asyncio
import itertools
import math
from pathlib import Path

import pytest

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.schemas.maps import MapSpec, TownBoundary, TrueSize
from genai_social.media import maps
from genai_social.media.geo import NaturalEarth, Shape, bbox_of
from genai_social.media.geo_fetch import ATTRIBUTION
from genai_social.media.maps import (
    MapPlanner,
    MapRenderer,
    View,
    between,
    ease,
    fit,
    pulse,
    span,
)
from tests.render_helpers import duration, frame, needs_ffmpeg, pixel, streams
from tests.test_geo import FakeFetch, countries_json, nominatim, town_result

EARTH = NaturalEarth()


class FakeDetail:
    """The detailed data, from the repository's own 110m shapes."""

    def __init__(self) -> None:
        self.boxes: list[tuple[float, float, float, float]] = []
        self.towns: list[str] = []

    async def countries(self, box):  # type: ignore[no-untyped-def]
        self.boxes.append(box)
        return EARTH.countries()

    async def town(self, name: str, country: str | None) -> Shape:
        self.towns.append(name)
        return Shape(name, [[[(4.0, 51.4), (4.2, 51.4), (4.2, 51.5), (4.0, 51.5)]]])


@pytest.fixture
def small(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 108x192 picture at 5 frames a second, with the same 3x drawing."""
    monkeypatch.setattr(maps, "SIZE", (108, 192))
    monkeypatch.setattr(maps, "FPS", 5)


# --- Easing: nothing moves in a straight line ---


def test_easing_starts_and_ends_slowly() -> None:
    assert ease(0) == 0 and ease(1) == 1 and ease(0.5) == pytest.approx(0.5)
    assert ease(0.1) < 0.01  # slow start
    assert 1 - ease(0.9) < 0.01  # slow stop
    assert ease(-3) == 0 and ease(7) == 1


def test_easing_is_never_linear_and_never_goes_backwards() -> None:
    values = [ease(n / 100) for n in range(101)]
    assert values == sorted(values)
    linear = max(abs(v - n / 100) for n, v in enumerate(values))
    assert linear > 0.1  # far from a straight line
    speeds = [b - a for a, b in itertools.pairwise(values)]
    assert (
        speeds[0] < speeds[len(speeds) // 2] and speeds[-1] < speeds[len(speeds) // 2]
    )


def test_a_pulse_breathes_smoothly() -> None:
    assert pulse(0, 2) == pytest.approx(0)
    assert pulse(1, 2) == pytest.approx(1)
    assert pulse(2, 2) == pytest.approx(0)
    assert pulse(0.05, 2) < 0.03  # eases away from its rest, like a sine


def test_a_span_waits_then_eases_then_holds() -> None:
    assert span(0.5, 1.0, 2.0) == 0
    assert 0 < span(1.5, 1.0, 2.0) < 0.5
    assert span(5, 1.0, 2.0) == 1
    assert span(0.9, 1.0, 0) == 0 and span(1.1, 1.0, 0) == 1


# --- Camera ---


def test_a_view_fits_the_box_with_a_margin() -> None:
    view = fit((0, 0, 10, 10), padding=0.1)
    west, south, east, north = view.bbox()
    assert west < 0 and south < 0 and east > 10 and north > 10  # the whole box shows
    assert (east - west) * 0.8 == pytest.approx(10, rel=0.15)


def test_the_camera_moves_with_ease_and_zooms_by_ratio() -> None:
    wide, close = View(0, 0, 100), View(1, 1, 10_000)
    assert between(wide, close, 0).scale == pytest.approx(wide.scale)
    assert between(wide, close, 1).scale == pytest.approx(close.scale)
    middle = between(wide, close, 0.5)
    assert middle.scale == pytest.approx(1000)  # halfway in perceived zoom (a ratio)
    assert middle.cx == pytest.approx(0.5)
    early = between(wide, close, 0.1)
    assert early.cx < 0.01 and early.scale < 130  # eased: hardly moved yet


def test_every_camera_move_eases_in_and_out() -> None:
    plan = asyncio.run(
        MapPlanner(EARTH, FakeDetail()).plan(
            MapSpec(regions=("France", "Brazil"), focus="border"), 8
        )
    )
    begin, finish = plan.move_s
    steps = [maps._view_at(plan, begin + (finish - begin) * n / 60) for n in range(61)]
    zoom = [math.log(v.scale) for v in steps]
    speeds = [b - a for a, b in itertools.pairwise(zoom)]
    assert speeds[0] < 0.02 * max(speeds) and speeds[-1] < 0.02 * max(speeds)


# --- Plans ---


def plan_of(spec: MapSpec, detail: FakeDetail | None = None, seconds: float = 6):  # type: ignore[no-untyped-def]
    return asyncio.run(MapPlanner(EARTH, detail).plan(spec, seconds))


def test_two_regions_that_touch_zoom_to_their_border() -> None:
    plan = plan_of(MapSpec(regions=("France", "Brazil"), focus="border"))
    west, south, east, north = plan.end.bbox()
    # French Guiana's border with Brazil is in view.
    assert west < -52.5 < east and south < 3.0 < north
    assert east - west < 12  # and it is a close view
    assert plan.end.scale > plan.start.scale * 5  # a long zoom in
    assert [f.name for f in plan.fills] == ["France", "Brazil"]
    assert plan.fills[0].start_s > plan.move_s[1]  # highlights wait for the camera
    assert {p.text for p in plan.pins} == {"France", "Brazil"}


def test_labels_sit_on_the_part_of_each_country_that_shows() -> None:
    plan = plan_of(MapSpec(regions=("France", "Brazil"), focus="border"))
    box = plan.end.bbox()
    for pin in plan.pins:
        assert box[0] <= pin.lon <= box[2] and box[1] <= pin.lat <= box[3], pin.text


def test_a_route_marks_places_in_order() -> None:
    plan = plan_of(MapSpec(places=("Lisbon", "Paris", "Berlin"), route=True))
    assert [p.name for p, _ in plan.places] == ["Lisbon", "Paris", "Berlin"]
    times = [when for _, when in plan.places]
    assert times == sorted(times) and len(set(times)) == 3
    assert plan.route and plan.sea
    lon, _ = (plan.end.cx, plan.end.cy)
    assert math.degrees(lon) == pytest.approx(math.degrees(plan.end.cx))


def test_a_true_size_scene_keeps_the_camera_still_and_slides_one_shape() -> None:
    plan = plan_of(MapSpec(true_size=TrueSize(region="Greenland", over="Africa")))
    assert plan.start == plan.end and plan.move_s == (0, 0)
    assert plan.slide is not None
    assert plan.areas_km2["Africa"] / plan.areas_km2["Greenland"] == pytest.approx(
        13.8, rel=0.15
    )
    assert {p.text for p in plan.pins} == {"Africa", "Greenland"}
    moved_label = next(p for p in plan.pins if p.text == "Greenland")
    assert moved_label.start_s >= plan.slide[2] + plan.slide[3]  # after it arrives


def test_a_town_map_needs_openstreetmap_and_credits_it() -> None:
    spec = MapSpec(boundaries=(TownBoundary(name="Baarle-Hertog", country="be"),))
    with pytest.raises(StepFailed, match="OpenStreetMap"):
        plan_of(spec, None)
    detail = FakeDetail()
    plan = plan_of(spec, detail)
    assert plan.credit == ATTRIBUTION and not plan.sea
    assert detail.towns == ["Baarle-Hertog"]
    assert plan.fills[0].by_zoom is not None  # a speck shows where the camera goes
    assert plan.end.scale > 100_000  # right in


def test_detail_is_only_fetched_for_where_the_camera_comes_close() -> None:
    detail = FakeDetail()
    plan_of(MapSpec(regions=("France", "Brazil"), focus="border"), detail)
    [box] = detail.boxes
    assert box[2] - box[0] < 90  # the way in to the border, not the whole world
    assert box[0] < -52.5 < box[2] and box[1] < 3.0 < box[3]
    world = FakeDetail()
    plan_of(MapSpec(), world)
    assert world.boxes == []  # a world view needs only the 110m data


def test_the_animation_lasts_as_long_as_the_narration_needs() -> None:
    assert plan_of(MapSpec(regions=("France",)), seconds=30).duration_s == 30
    assert plan_of(MapSpec(regions=("France",)), seconds=1).duration_s > 4


def test_an_unknown_region_is_refused_with_suggestions() -> None:
    with pytest.raises(LookupError, match="Brazil"):
        plan_of(MapSpec(regions=("Brasil",)))


# --- Real renders, tiny ---


@needs_ffmpeg
@pytest.mark.usefixtures("small")
def test_a_map_video_is_made_and_it_moves(tmp_path: Path) -> None:
    target = tmp_path / "map.mp4"
    spec = MapSpec(regions=("France", "Brazil"), focus="border")
    rendered = asyncio.run(MapRenderer(EARTH, FakeDetail()).render(spec, 3, target))
    video = streams(target)["video"]
    assert (video["width"], video["height"]) == (108, 192)
    assert duration(target) >= 3
    assert {label.text for label in rendered.labels} == {"France", "Brazil"}
    assert all(
        label.x is not None
        and label.y is not None
        and 0 < label.x < 1
        and 0 < label.y < 1
        for label in rendered.labels
    )
    first, last = frame(target, 0.0), frame(target, duration(target) - 0.3)
    assert first != last
    assert rendered.credit is None


@needs_ffmpeg
@pytest.mark.usefixtures("small")
def test_highlights_fade_in_after_the_camera_settles(tmp_path: Path) -> None:
    target = tmp_path / "map.mp4"
    spec = MapSpec(regions=("Brazil",))
    asyncio.run(MapRenderer(EARTH, None).render(spec, 3, target))
    end = frame(target, duration(target) - 0.3)

    # Brazil's yellow highlight is somewhere in the last frame, and not in the first.
    def yellow(data: bytes) -> int:
        return sum(
            1 for i in range(0, len(data), 3) if data[i] > 150 and data[i + 2] < 90
        )

    assert yellow(frame(target, 0.0)) == 0
    assert yellow(end) > 100


@needs_ffmpeg
@pytest.mark.usefixtures("small")
def test_a_map_picture_is_its_final_frame(tmp_path: Path) -> None:
    target = tmp_path / "map.png"
    asyncio.run(
        MapRenderer(EARTH, None).render(MapSpec(regions=("Brazil",)), 3, target)
    )
    data = frame(target)
    assert any(pixel(data, 108, x, 96)[0] > 150 for x in range(108))  # highlighted


@needs_ffmpeg
@pytest.mark.usefixtures("small")
def test_true_size_slides_a_shape_over_the_other(tmp_path: Path) -> None:
    target = tmp_path / "size.mp4"
    spec = MapSpec(true_size=TrueSize(region="Greenland", over="Africa"))
    rendered = asyncio.run(MapRenderer(EARTH, None).render(spec, 3, target))
    assert rendered.areas_km2["Greenland"] < rendered.areas_km2["Africa"] / 10
    assert frame(target, 1.0) != frame(target, duration(target) - 0.3)


@needs_ffmpeg
@pytest.mark.usefixtures("small")
def test_a_town_map_carries_the_osm_credit_and_draws_the_town(tmp_path: Path) -> None:
    target = tmp_path / "town.mp4"
    spec = MapSpec(boundaries=(TownBoundary(name="Baarle", country="be"),))
    rendered = asyncio.run(MapRenderer(EARTH, FakeDetail()).render(spec, 3, target))
    assert rendered.credit == ATTRIBUTION
    last = frame(target, duration(target) - 0.3)
    assert any(last[i] > 150 and last[i + 2] < 90 for i in range(0, len(last), 3))


@needs_ffmpeg
@pytest.mark.usefixtures("small")
def test_the_fetched_towns_geometry_is_what_gets_drawn(tmp_path: Path) -> None:
    from genai_social.media import geo_fetch

    fetch = FakeFetch(
        {
            geo_fetch.NOMINATIM: nominatim(town_result()),
            geo_fetch.NATURAL_EARTH_10M: countries_json(),
        }
    )
    detail = geo_fetch.CachedDetail(tmp_path / "cache", fetch)
    spec = MapSpec(boundaries=(TownBoundary(name="Baarle", country="be"),))
    plan = asyncio.run(MapPlanner(EARTH, detail).plan(spec, 3))
    assert bbox_of(plan.fills[0].polygons) == (4, 51, 4.1, 51.1)
