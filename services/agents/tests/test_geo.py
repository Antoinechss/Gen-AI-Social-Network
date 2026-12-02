"""The geography under code-made maps: the projection, clipping, true size, area, label
anchors, and the detailed data's fetching and cache."""

import asyncio
import json
import math
from pathlib import Path

import pytest

from genai_social.agents.reasoning.context import StepFailed
from genai_social.media import geo, geo_fetch
from genai_social.media.geo import (
    NaturalEarth,
    Polygon,
    Slide,
    UnknownName,
    anchor_in,
    area_km2,
    bbox_of,
    clip_polygons,
    contains,
    grow,
    mercator,
)
from genai_social.media.geo_fetch import ATTRIBUTION, CachedDetail, HttpFetch

EARTH = NaturalEarth()
SQUARE: Polygon = [[(0, 0), (10, 0), (10, 10), (0, 10)]]
WITH_HOLE: Polygon = [
    [(0, 0), (10, 0), (10, 10), (0, 10)],
    [(4, 4), (6, 4), (6, 6), (4, 6)],
]


# --- Names ---


def test_countries_cities_and_continents_are_found_by_name() -> None:
    assert EARTH.country("brazil").name == "Brazil"
    assert EARTH.place("Lisbon").country == "Portugal"
    africa = EARTH.region("Africa")
    assert africa.name == "Africa" and len(africa.polygons) > 40
    assert EARTH.region("Greenland").name == "Greenland"


def test_an_unknown_name_says_what_was_meant() -> None:
    with pytest.raises(UnknownName, match="United States of America"):
        EARTH.country("United States")
    with pytest.raises(UnknownName, match="Lisbon"):
        EARTH.place("Lisboa")
    with pytest.raises(UnknownName, match="Africa"):
        EARTH.region("Afrika")  # continents are suggested too
    with pytest.raises(UnknownName):
        EARTH.region("Atlantis")


# --- Projection and boxes ---


def test_mercator_is_centred_and_stretches_towards_the_poles() -> None:
    assert mercator(0, 0) == (0.0, pytest.approx(0))
    assert mercator(90, 0)[0] == pytest.approx(math.pi / 2)
    assert (
        mercator(0, 60)[1] > 2 * mercator(0, 30)[1] * 0.9
    )  # growing faster than latitude
    assert mercator(0, 89.9)[1] == mercator(0, 84)[1]  # stops at the limit


def test_a_box_grows_by_a_share_and_never_below_a_size() -> None:
    assert grow((0, 0, 10, 20), 0.5) == (-5.0, -10.0, 15.0, 30.0)
    assert grow((0, 0, 1, 1), 0, at_least=4) == (-1.5, -1.5, 2.5, 2.5)


def test_clipping_keeps_what_is_inside_and_cuts_the_rest() -> None:
    [clipped] = clip_polygons([SQUARE], (5, 5, 20, 20))
    assert bbox_of([clipped]) == (5, 5, 10, 10)
    assert clip_polygons([SQUARE], (20, 20, 30, 30)) == []
    [inside] = clip_polygons([SQUARE], (-5, -5, 20, 20))
    assert inside[0] == SQUARE[0]


def test_clipping_drops_a_hole_that_leaves() -> None:
    [kept] = clip_polygons([WITH_HOLE], (-1, -1, 11, 11))
    assert len(kept) == 2
    [cut] = clip_polygons([WITH_HOLE], (7, 7, 11, 11))
    assert len(cut) == 1


def test_points_are_inside_a_polygon_unless_in_a_hole() -> None:
    assert contains(WITH_HOLE, 2, 2)
    assert not contains(WITH_HOLE, 5, 5)
    assert not contains(WITH_HOLE, 11, 5)


def test_a_label_goes_on_the_part_of_the_country_that_shows() -> None:
    brazil = EARTH.country("Brazil")
    guiana_side = (-55, 1, -50, 6)  # only the northern tip of Brazil is in this box
    lon, lat = anchor_in(brazil.polygons, guiana_side)
    assert (
        guiana_side[0] <= lon <= guiana_side[2]
        and guiana_side[1] <= lat <= guiana_side[3]
    )
    assert any(contains(p, lon, lat) for p in brazil.polygons)
    middle = anchor_in(brazil.polygons, (100, 0, 110, 10))  # nowhere near
    assert middle == (105, 5)


def test_a_scattered_shape_is_labelled_on_its_biggest_piece() -> None:
    big: Polygon = [[(0, 0), (8, 0), (8, 8), (0, 8)]]
    small: Polygon = [[(9, 0), (10, 0), (10, 1), (9, 1)]]
    lon, lat = anchor_in([small, big], (0, 0, 10, 10))
    assert contains(big, lon, lat)


# --- True size ---


def test_a_shape_that_slides_keeps_its_area_and_changes_its_mercator_size() -> None:
    greenland = EARTH.region("Greenland")
    africa = EARTH.region("Africa")
    start = _centre(bbox_of(greenland.polygons))
    end = _centre(bbox_of(africa.polygons))
    slide = Slide.between(start, end)
    for progress in (0, 0.3, 1):
        moved = slide.apply(greenland.polygons, progress)
        assert area_km2(moved) == pytest.approx(area_km2(greenland.polygons), rel=0.03)
    arrived = slide.apply(greenland.polygons, 1)
    centre = _centre(bbox_of(arrived))
    assert centre[0] == pytest.approx(end[0], abs=8) and centre[1] == pytest.approx(
        end[1], abs=8
    )
    shown = lambda polygons: _mercator_span(bbox_of(polygons))
    assert shown(arrived) < 0.4 * shown(
        greenland.polygons
    )  # drawn far smaller on the equator


def test_sliding_to_the_same_place_does_nothing() -> None:
    slide = Slide.between((10, 20), (10, 20))
    moved = slide.apply([SQUARE], 1)
    assert moved[0][0][2] == pytest.approx((10, 10))


def _centre(box: geo.BBox) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _mercator_span(box: geo.BBox) -> float:
    (x0, y0), (x1, y1) = mercator(box[0], box[1]), mercator(box[2], box[3])
    return (x1 - x0) * (y1 - y0)


def test_areas_are_close_to_the_real_ones() -> None:
    real = {"Greenland": 2.17e6, "Brazil": 8.52e6, "Africa": 30.37e6, "France": 0.64e6}
    for name, expected in real.items():
        assert area_km2(EARTH.region(name).polygons) == pytest.approx(
            expected, rel=0.12
        )
    assert area_km2([WITH_HOLE]) < area_km2([SQUARE])  # a hole is not counted


# --- Detailed data ---


class FakeFetch:
    def __init__(self, answers: dict[str, bytes]) -> None:
        self.answers = answers
        self.asked: list[str] = []

    async def get(self, url: str, *, max_bytes: int = geo_fetch.MAX_BYTES) -> bytes:
        self.asked.append(url)
        for start, data in self.answers.items():
            if url.startswith(start):
                return data
        raise StepFailed("not here")


def countries_json() -> bytes:
    square = {
        "type": "Polygon",
        "coordinates": [[[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]],
    }
    far = {
        "type": "MultiPolygon",
        "coordinates": [[[[50, 50], [60, 50], [60, 60], [50, 50]]]],
    }
    properties = {"ADMIN": "Squareland", "CONTINENT": "Nowhere"}
    return json.dumps(
        {
            "features": [
                {"properties": properties, "geometry": square},
                {
                    "properties": {"ADMIN": "Faraway", "CONTINENT": "Nowhere"},
                    "geometry": far,
                },
            ]
        }
    ).encode()


def nominatim(*results: dict) -> bytes:
    return json.dumps(list(results)).encode()


def town_result(**changes: object) -> dict:
    result = {
        "category": "boundary",
        "osm_type": "relation",
        "geojson": {
            "type": "Polygon",
            "coordinates": [[[4, 51], [4.1, 51], [4.1, 51.1], [4, 51]]],
        },
    }
    return result | changes


def test_ten_metre_countries_are_cut_to_the_box_and_cached(tmp_path: Path) -> None:
    fetch = FakeFetch({geo_fetch.NATURAL_EARTH_10M: countries_json()})
    detail = CachedDetail(tmp_path, fetch)
    shapes = asyncio.run(detail.countries((2, 2, 6, 6)))
    assert [s.name for s in shapes] == ["Squareland"]  # Faraway is outside the box
    assert bbox_of(shapes[0].polygons)[0] >= 1.5  # cut to the box (rounded out)
    again = asyncio.run(CachedDetail(tmp_path, FakeFetch({})).countries((2, 2, 6, 6)))
    assert [s.name for s in again] == ["Squareland"]  # from the cache: nothing fetched
    assert len(fetch.asked) == 1


def test_data_in_an_unexpected_format_is_refused(tmp_path: Path) -> None:
    fetch = FakeFetch(
        {geo_fetch.NATURAL_EARTH_10M: b'{"features": [{"properties": {}}]}'}
    )
    with pytest.raises(StepFailed, match="expected format"):
        asyncio.run(CachedDetail(tmp_path, fetch).countries((0, 0, 1, 1)))


def test_a_town_border_is_fetched_once_and_kept(tmp_path: Path) -> None:
    fetch = FakeFetch({geo_fetch.NOMINATIM: nominatim(town_result())})
    detail = CachedDetail(tmp_path, fetch)
    shape = asyncio.run(detail.town("Baarle", "be"))
    assert shape.name == "Baarle" and bbox_of(shape.polygons) == (4, 51, 4.1, 51.1)
    assert "countrycodes=be" in fetch.asked[0] and "polygon_geojson=1" in fetch.asked[0]
    asyncio.run(CachedDetail(tmp_path, FakeFetch({})).town("Baarle", "be"))
    assert len(fetch.asked) == 1
    assert "OpenStreetMap" in ATTRIBUTION and "©" in ATTRIBUTION


@pytest.mark.parametrize(
    "answer",
    [
        nominatim(),
        nominatim(town_result(category="place")),
        nominatim(town_result(osm_type="node")),
        nominatim(town_result(geojson={"type": "Point", "coordinates": [1, 2]})),
    ],
    ids=["nothing", "not a boundary", "not a relation", "not an area"],
)
def test_a_name_with_no_border_is_unknown_and_not_asked_again(
    tmp_path: Path, answer: bytes
) -> None:
    fetch = FakeFetch({geo_fetch.NOMINATIM: answer})
    detail = CachedDetail(tmp_path, fetch)
    for _ in range(2):
        with pytest.raises(UnknownName):
            asyncio.run(detail.town("Nowhere", None))
    assert len(fetch.asked) == 1


def test_an_unreadable_answer_is_an_error_not_a_missing_town(tmp_path: Path) -> None:
    fetch = FakeFetch({geo_fetch.NOMINATIM: b"<html>busy</html>"})
    with pytest.raises(StepFailed):
        asyncio.run(CachedDetail(tmp_path, fetch).town("Baarle", None))


@pytest.mark.parametrize(
    "url",
    [
        "http://nominatim.openstreetmap.org/search?q=x",
        "https://evil.example/ne.geojson",
        "https://raw.githubusercontent.com.evil.example/x",
        "https://user@nominatim.openstreetmap.org/",
        "file:///etc/passwd",
    ],
)
def test_only_the_two_known_hosts_are_ever_contacted(url: str) -> None:
    with pytest.raises(StepFailed, match="known hosts"):
        asyncio.run(HttpFetch().get(url))


def test_nominatim_gets_an_identifying_agent_without_personal_details() -> None:
    assert HttpFetch()._user_agent == geo_fetch.DEFAULT_USER_AGENT
    assert "@" not in geo_fetch.DEFAULT_USER_AGENT
