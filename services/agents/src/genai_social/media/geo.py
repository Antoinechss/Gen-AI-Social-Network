"""Geography for code-made maps: shapes, the Mercator projection, and the maths that
moving a country over another needs (true size).

Shapes are lists of polygons, each a list of rings (the first is the outline, the rest
are holes) of (longitude, latitude) points in degrees.
"""

import difflib
import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Protocol

Point = tuple[float, float]
Ring = list[Point]
Polygon = list[Ring]
BBox = tuple[float, float, float, float]
"""min longitude, min latitude, max longitude, max latitude."""

DATA_DIR = Path(__file__).resolve().parents[3] / "data" / "natural_earth"
EARTH_RADIUS_KM = 6371.0088
MAX_LATITUDE = 84.0
"""Mercator stretches the poles to infinity: maps stop here."""


@dataclass(frozen=True)
class Shape:
    name: str
    polygons: list[Polygon]
    continent: str | None = None


@dataclass(frozen=True)
class Place:
    name: str
    country: str
    lon: float
    lat: float


class UnknownName(LookupError):
    """A name isn't in the map data; the message suggests close ones."""


# --- Projection ---


def mercator(lon: float, lat: float) -> Point:
    """Web Mercator in radians: x east, y north."""
    lat = max(-MAX_LATITUDE, min(MAX_LATITUDE, lat))
    return math.radians(lon), math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def project_polygon(polygon: Polygon) -> list[list[Point]]:
    return [[mercator(lon, lat) for lon, lat in ring] for ring in polygon]


def bbox_of(polygons: Sequence[Polygon]) -> BBox:
    lons = [lon for polygon in polygons for ring in polygon for lon, _ in ring]
    lats = [lat for polygon in polygons for ring in polygon for _, lat in ring]
    return min(lons), min(lats), max(lons), max(lats)


def bbox_union(boxes: Sequence[BBox]) -> BBox:
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def overlaps(a: BBox, b: BBox) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def grow(box: BBox, share: float, at_least: float = 0.0) -> BBox:
    """The box, bigger by `share` of its size on every side, and at least
    `at_least` degrees across."""
    width, height = box[2] - box[0], box[3] - box[1]
    dx = max(width * (1 + 2 * share), at_least) / 2
    dy = max(height * (1 + 2 * share), at_least) / 2
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return cx - dx, cy - dy, cx + dx, cy + dy


# --- Clipping ---


def _clip_edge(ring: Ring, inside, cross) -> Ring:  # type: ignore[no-untyped-def]
    out: Ring = []
    for index, current in enumerate(ring):
        previous = ring[index - 1]
        if inside(current):
            if not inside(previous):
                out.append(cross(previous, current))
            out.append(current)
        elif inside(previous):
            out.append(cross(previous, current))
    return out


def clip_ring(ring: Ring, box: BBox) -> Ring:
    """Sutherland-Hodgman clipping to a rectangle. Empty if the ring is outside."""
    x0, y0, x1, y1 = box

    def at_x(x: float):  # type: ignore[no-untyped-def]
        def cross(a: Point, b: Point) -> Point:
            t = (x - a[0]) / (b[0] - a[0])
            return x, a[1] + t * (b[1] - a[1])

        return cross

    def at_y(y: float):  # type: ignore[no-untyped-def]
        def cross(a: Point, b: Point) -> Point:
            t = (y - a[1]) / (b[1] - a[1])
            return a[0] + t * (b[0] - a[0]), y

        return cross

    for inside, cross in (
        (lambda p: p[0] >= x0, at_x(x0)),
        (lambda p: p[0] <= x1, at_x(x1)),
        (lambda p: p[1] >= y0, at_y(y0)),
        (lambda p: p[1] <= y1, at_y(y1)),
    ):
        if not ring:
            return []
        ring = _clip_edge(ring, inside, cross)
    return ring if len(ring) >= 3 else []


def clip_polygons(polygons: Sequence[Polygon], box: BBox) -> list[Polygon]:
    """Only what's inside `box`; holes that vanish are dropped."""
    clipped = []
    for polygon in polygons:
        outline = clip_ring(polygon[0], box)
        if outline:
            holes = [h for h in (clip_ring(ring, box) for ring in polygon[1:]) if h]
            clipped.append([outline, *holes])
    return clipped


# --- Where to put a label ---


def contains(polygon: Polygon, lon: float, lat: float) -> bool:
    """Whether the point is inside the polygon (holes excluded), by ray casting."""
    inside = False
    for ring in polygon:
        crossings = False
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True):
            if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (
                y2 - y1
            ) + x1:
                crossings = not crossings
        if crossings:
            inside = not inside  # even-odd: a hole turns it back off
    return inside


def anchor_in(polygons: Sequence[Polygon], box: BBox, cells: int = 14) -> Point:
    """A point on land inside `box`, in the part of the shape that shows most: so a
    label sits on the country even when most of it is off screen, and on the biggest
    piece of a scattered shape. The middle of the box if none of it shows."""
    best: list[Point] = []
    for polygon in polygons:
        found: list[Point] = []
        for row in range(cells * 2):
            for column in range(cells):
                lon = box[0] + (column + 0.5) / cells * (box[2] - box[0])
                lat = box[1] + (row + 0.5) / (cells * 2) * (box[3] - box[1])
                if contains(polygon, lon, lat):
                    found.append((lon, lat))
        if len(found) > len(best):
            best = found
    if not best:
        return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return sum(p[0] for p in best) / len(best), sum(p[1] for p in best) / len(best)


# --- Moving a shape over the globe (true size) ---

Vector = tuple[float, float, float]


def to_vector(lon: float, lat: float) -> Vector:
    lo, la = math.radians(lon), math.radians(lat)
    return math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)


def to_lonlat(v: Vector) -> Point:
    x, y, z = v
    return math.degrees(math.atan2(y, x)), math.degrees(math.asin(max(-1, min(1, z))))


def _cross(a: Vector, b: Vector) -> Vector:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _dot(a: Vector, b: Vector) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def rotate(v: Vector, axis: Vector, angle: float) -> Vector:
    """Rodrigues' rotation of v around the unit vector `axis`."""
    cos, sin = math.cos(angle), math.sin(angle)
    cross = _cross(axis, v)
    dot = _dot(axis, v) * (1 - cos)
    return (
        v[0] * cos + cross[0] * sin + axis[0] * dot,
        v[1] * cos + cross[1] * sin + axis[1] * dot,
        v[2] * cos + cross[2] * sin + axis[2] * dot,
    )


@dataclass(frozen=True)
class Slide:
    """The turn of the globe that carries one point to another along the shortest way.
    Everything else on the sphere turns with it, so shapes keep their true size and
    shape, and only their Mercator drawing changes."""

    axis: Vector
    angle: float

    @classmethod
    def between(cls, start: Point, end: Point) -> "Slide":
        a, b = to_vector(*start), to_vector(*end)
        axis = _cross(a, b)
        length = math.sqrt(_dot(axis, axis))
        if length < 1e-12:
            return cls((0.0, 0.0, 1.0), 0.0)
        angle = math.atan2(length, _dot(a, b))
        return cls((axis[0] / length, axis[1] / length, axis[2] / length), angle)

    def apply(self, polygons: Sequence[Polygon], progress: float) -> list[Polygon]:
        """The shapes `progress` (0 to 1) of the way."""
        angle = self.angle * progress
        return [
            [
                [
                    to_lonlat(rotate(to_vector(lon, lat), self.axis, angle))
                    for lon, lat in ring
                ]
                for ring in polygon
            ]
            for polygon in polygons
        ]


# --- Area ---


def ring_area_km2(ring: Ring) -> float:
    """Of a ring on the sphere (Chamberlain and Duquette): good to a few percent,
    which is what 110m outlines allow."""
    total = 0.0
    for index, (lon, lat) in enumerate(ring):
        next_lon, next_lat = ring[(index + 1) % len(ring)]
        delta = math.radians(next_lon - lon)
        delta = (delta + math.pi) % (2 * math.pi) - math.pi
        total += delta * (
            2 + math.sin(math.radians(lat)) + math.sin(math.radians(next_lat))
        )
    return abs(total) * EARTH_RADIUS_KM**2 / 2


def area_km2(polygons: Sequence[Polygon]) -> float:
    return sum(
        ring_area_km2(polygon[0]) - sum(ring_area_km2(hole) for hole in polygon[1:])
        for polygon in polygons
    )


# --- Natural Earth, 110m, in the repository ---


class GeoData(Protocol):
    """The map data for world views. A source with more detail has the same shape of
    answers (see media/geo_fetch.py)."""

    def country(self, name: str) -> Shape: ...

    def continent(self, name: str) -> Shape | None:
        """The union of a continent's countries; None if `name` isn't one."""
        ...

    def region(self, name: str) -> Shape:
        """A country, or else a continent."""
        ...

    def place(self, name: str) -> Place: ...

    def countries(self) -> list[Shape]: ...


@cache
def natural_earth() -> "NaturalEarth":
    """The one instance: its data is parsed once per process."""
    return NaturalEarth()


def _suggest(name: str, known: Sequence[str]) -> str:
    close = difflib.get_close_matches(name, known, n=3, cutoff=0.5)
    return f"; did you mean {', '.join(repr(c) for c in close)}?" if close else ""


class NaturalEarth:
    """The 110m countries and cities in data/natural_earth/ (public domain)."""

    def __init__(self, folder: Path = DATA_DIR) -> None:
        self._folder = folder

    @cache  # noqa: B019 - one instance per process
    def countries(self) -> list[Shape]:
        data = json.loads((self._folder / "countries.json").read_text("utf-8"))
        return [Shape(c["name"], c["polygons"], c["continent"]) for c in data]

    @cache  # noqa: B019
    def _places(self) -> list[Place]:
        data = json.loads((self._folder / "places.json").read_text("utf-8"))
        return [Place(p["name"], p["country"], p["lon"], p["lat"]) for p in data]

    def country(self, name: str) -> Shape:
        for shape in self.countries():
            if shape.name.casefold() == name.strip().casefold():
                return shape
        known = [s.name for s in self.countries()]
        raise UnknownName(f"no country named {name!r}{_suggest(name, known)}")

    def continent(self, name: str) -> Shape | None:
        found = [
            s
            for s in self.countries()
            if (s.continent or "").casefold() == name.strip().casefold()
        ]
        if not found:
            return None
        return Shape(found[0].continent or name, [p for s in found for p in s.polygons])

    def region(self, name: str) -> Shape:
        """A continent, or else a country: a mistake suggests either."""
        if shape := self.continent(name):
            return shape
        try:
            return self.country(name)
        except UnknownName:
            known = [s.name for s in self.countries()]
            known += sorted({s.continent for s in self.countries() if s.continent})
            raise UnknownName(
                f"no country or continent named {name!r}{_suggest(name, known)}"
            ) from None

    def place(self, name: str) -> Place:
        for place in self._places():
            if place.name.casefold() == name.strip().casefold():
                return place
        raise UnknownName(
            f"no city named {name!r}{_suggest(name, [p.name for p in self._places()])}"
        )
