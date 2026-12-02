"""Maps and animations drawn in code, with no video model: Natural Earth countries (110m
for world views, 10m once zoomed in), OpenStreetMap town borders, a camera, highlights,
markers, routes, and a country sliding over another to show its true size.

The look: every frame is drawn at 3x and averaged down (smooth edges), at 30 fps in
1080x1920, and every move, fade and pulse eases in and out (never linear). Text isn't
drawn here: the renderer says where the labels go, and media/overlay.py draws them.
"""

import asyncio
import itertools
import math
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw

from genai_social.agents.reasoning.context import StepFailed
from genai_social.agents.schemas.maps import MapSpec
from genai_social.agents.schemas.overlay import Label
from genai_social.media import ffmpeg
from genai_social.media.geo import (
    BBox,
    GeoData,
    Place,
    Polygon,
    Shape,
    Slide,
    anchor_in,
    area_km2,
    bbox_of,
    bbox_union,
    grow,
    mercator,
    overlaps,
)
from genai_social.media.geo_fetch import ATTRIBUTION, Detail

FPS = 30
SIZE = (1080, 1920)
SUPERSAMPLE = 3
DETAIL_FROM = 1200.0
"""Scale (pixels per Mercator radian, at 1080 wide) where 10m data starts to fade in,"""
DETAIL_FULL = 1800.0
"""and where it has replaced the 110m data."""
LAND_FADE = (15000.0, 150000.0)
"""Town maps: the country outlines fade out between these scales."""

Color = tuple[int, int, int]


@dataclass(frozen=True)
class MapStyle:
    ocean: Color = (11, 29, 51)
    land: Color = (31, 59, 87)
    plain: Color = (16, 28, 43)
    """The background of town maps, where there is no sea."""
    border: Color = (120, 150, 180)
    accent: Color = (255, 183, 3)
    accent_two: Color = (63, 167, 214)
    slide: Color = (242, 92, 84)
    route: Color = (255, 255, 255)


# --- Easing: no motion, fade or pulse is linear ---


def ease(t: float) -> float:
    """Cubic ease-in-out, 0 to 1."""
    t = max(0.0, min(1.0, t))
    return 4 * t**3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def span(t: float, start: float, length: float) -> float:
    """How far (eased, 0 to 1) something is that starts at `start` and takes `length`."""
    return ease((t - start) / length) if length > 0 else float(t >= start)


def pulse(t: float, period: float) -> float:
    """0 to 1 and back, smoothly (a sine: slow at both ends)."""
    return 0.5 - 0.5 * math.cos(2 * math.pi * t / period)


# --- Camera ---


@dataclass(frozen=True)
class View:
    cx: float
    cy: float
    """The centre, in Mercator radians."""
    scale: float
    """Pixels (of the 1080-wide output) per Mercator radian."""

    def bbox(self) -> BBox:
        """The longitudes and latitudes it shows."""
        half_x, half_y = SIZE[0] / 2 / self.scale, SIZE[1] / 2 / self.scale

        def latitude(y: float) -> float:
            return math.degrees(2 * math.atan(math.exp(y)) - math.pi / 2)

        return (
            math.degrees(self.cx - half_x),
            latitude(self.cy - half_y),
            math.degrees(self.cx + half_x),
            latitude(self.cy + half_y),
        )


def fit(box: BBox, padding: float = 0.14) -> View:
    x0, y0 = mercator(box[0], box[1])
    x1, y1 = mercator(box[2], box[3])
    width, height = max(x1 - x0, 1e-7), max(y1 - y0, 1e-7)
    scale = min(
        SIZE[0] * (1 - 2 * padding) / width, SIZE[1] * (1 - 2 * padding) / height
    )
    return View((x0 + x1) / 2, (y0 + y1) / 2, scale)


def between(a: View, b: View, progress: float) -> View:
    """Pans and zooms from a to b. The zoom is a ratio (even to the eye), and both follow
    the same easing."""
    eased = ease(progress)
    return View(
        a.cx + (b.cx - a.cx) * eased,
        a.cy + (b.cy - a.cy) * eased,
        math.exp(math.log(a.scale) + (math.log(b.scale) - math.log(a.scale)) * eased),
    )


def to_screen(lon: float, lat: float, view: View) -> tuple[float, float]:
    x, y = mercator(lon, lat)
    return (
        (x - view.cx) * view.scale + SIZE[0] / 2,
        SIZE[1] / 2 - (y - view.cy) * view.scale,
    )


# --- The plan: everything decided before drawing ---


@dataclass
class Fill:
    """Shapes drawn in a colour, from `start_s` over `fade_s`."""

    name: str
    polygons: list[Polygon]
    color: Color
    start_s: float
    fade_s: float = 1.0
    by_zoom: tuple[float, float] | None = None
    """Shown as the camera comes closer (scale from, scale to), not at a time: so that
    something tiny shows where the camera is going."""
    detailed: list[Polygon] | None = None
    """The same, from the 10m data, for when the camera is close."""


@dataclass
class Pin:
    """A label for a point: placed on screen once the camera has settled."""

    text: str
    lon: float
    lat: float
    start_s: float


@dataclass
class Plan:
    start: View
    end: View
    move_s: tuple[float, float]
    fills: list[Fill] = field(default_factory=list)
    pins: list[Pin] = field(default_factory=list)
    places: list[tuple[Place, float]] = field(default_factory=list)
    """Markers, and when each appears."""
    route: bool = False
    slide: tuple[list[Polygon], Slide, float, float] | None = None
    """The shapes, how they turn, when it starts and how long it takes."""
    sea: bool = True
    """False for town maps: no ocean, and the country outlines fade away."""
    base: list[Shape] = field(default_factory=list)
    detail: list[Shape] = field(default_factory=list)
    duration_s: float = 8.0
    credit: str | None = None
    areas_km2: dict[str, float] = field(default_factory=dict)
    projections: dict[int, "_Projected"] = field(default_factory=dict)
    """Each polygon's Mercator points, kept for this render only. The polygons are
    alive as long as the plan is, so their ids can't be reused meanwhile."""


@dataclass(frozen=True)
class Rendered:
    labels: tuple[Label, ...]
    credit: str | None
    """Attribution the post must show (OpenStreetMap)."""
    areas_km2: dict[str, float]


def _centre(box: BBox) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _largest(polygons: list[Polygon]) -> Polygon:
    def size(polygon: Polygon) -> float:
        box = bbox_of([polygon])
        return (box[2] - box[0]) * (box[3] - box[1])

    return max(polygons, key=size)


def _border_box(a: Shape, b: Shape) -> BBox:
    """Where two shapes meet: their closest parts, and what is between them."""
    best: tuple[float, BBox] | None = None
    for pa in a.polygons:
        box_a = bbox_of([pa])
        for pb in b.polygons:
            box_b = bbox_of([pb])
            gap = max(0.0, max(box_a[0], box_b[0]) - min(box_a[2], box_b[2])) + max(
                0.0, max(box_a[1], box_b[1]) - min(box_a[3], box_b[3])
            )
            if overlaps(box_a, box_b):
                # Parts that touch: the area their boxes share, the part of the border.
                box = (
                    max(box_a[0], box_b[0]),
                    max(box_a[1], box_b[1]),
                    min(box_a[2], box_b[2]),
                    min(box_a[3], box_b[3]),
                )
            else:
                box = bbox_union([box_a, box_b])
            if (
                best is None
                or gap < best[0]
                or (gap == best[0] == 0 and _area(box) < _area(best[1]))
            ):
                best = gap, box
    assert best is not None
    return best[1]


def _area(box: BBox) -> float:
    return (box[2] - box[0]) * (box[3] - box[1])


class MapPlanner:
    def __init__(
        self, geo: GeoData, detail: Detail | None, style: MapStyle | None = None
    ) -> None:
        self._geo = geo
        self._detail = detail
        self._style = style or MapStyle()

    async def plan(self, spec: MapSpec, duration_s: float) -> Plan:
        if spec.boundaries:
            plan = await self._towns(spec)
        elif spec.true_size:
            plan = self._true_size(spec)
        else:
            plan = self._countries(spec)
        plan.base = self._geo.countries()
        await self._add_detail(plan)
        plan.duration_s = max(plan.duration_s, duration_s)
        return plan

    def _colors(self) -> tuple[Color, ...]:
        style = self._style
        return style.accent, style.accent_two, style.slide

    async def _towns(self, spec: MapSpec) -> Plan:
        if self._detail is None:
            raise StepFailed("town borders need OpenStreetMap data, which isn't set up")
        towns = [await self._detail.town(b.name, b.country) for b in spec.boundaries]
        shapes = [p for town in towns for p in town.polygons]
        end = fit(grow(bbox_of(shapes), 0.03), 0.07)
        # From the country's scale, so the zoom shows where the town is.
        start = fit(grow(bbox_of(shapes), 12.0, at_least=6.0), 0.1)
        plan = Plan(start, end, (0.5, 3.0), sea=False, credit=ATTRIBUTION)
        settled = plan.move_s[1] + 0.3
        for index, town in enumerate(towns):
            when = settled + 0.5 * index
            color = self._colors()[index % 3]
            plan.fills.append(
                Fill(town.name, town.polygons, color, when, by_zoom=(12000.0, 90000.0))
            )
            lon, lat = anchor_in(town.polygons, end.bbox())
            plan.pins.append(Pin(spec.boundaries[index].name, lon, lat, when + 0.9))
        plan.duration_s = settled + 0.5 * len(towns) + 2.0
        return plan

    def _true_size(self, spec: MapSpec) -> Plan:
        assert spec.true_size is not None
        moved = self._geo.region(spec.true_size.region)
        over = self._geo.region(spec.true_size.over)
        box = bbox_union([bbox_of(moved.polygons), bbox_of(over.polygons)])
        view = fit(grow(box, 0.04), 0.08)
        slide = Slide.between(
            _centre(bbox_of(moved.polygons)), _centre(bbox_of(over.polygons))
        )
        plan = Plan(view, view, (0.0, 0.0))
        plan.fills.append(Fill(over.name, over.polygons, self._style.accent_two, 0.2))
        plan.slide = (moved.polygons, slide, 1.4, 2.8)
        arrive = 1.4 + 2.8
        lon, lat = _centre(bbox_of(over.polygons))
        # The label of what slides goes under it where it lands; the other above.
        plan.pins.append(Pin(over.name, lon, lat + 22, 1.0))
        plan.pins.append(Pin(moved.name, lon, lat - 24, arrive + 0.2))
        plan.areas_km2 = {
            moved.name: area_km2(moved.polygons),
            over.name: area_km2(over.polygons),
        }
        plan.duration_s = arrive + 2.6
        return plan

    def _countries(self, spec: MapSpec) -> Plan:
        regions = [self._geo.region(name) for name in spec.regions]
        places = [self._geo.place(name) for name in spec.places]
        boxes = [bbox_of(r.polygons) for r in regions]
        if spec.focus == "border" and len(regions) >= 2:
            focus = _border_box(regions[0], regions[1])
        else:
            if places:
                lons, lats = [p.lon for p in places], [p.lat for p in places]
                boxes.append((min(lons), min(lats), max(lons), max(lats)))
            focus = bbox_union(boxes) if boxes else (-180, -55, 180, 80)
        end = fit(grow(focus, 0.1, at_least=3.0))
        zoom = bool(boxes)
        wide = fit(grow(bbox_union(boxes), 0.5, at_least=50.0), 0.1) if zoom else end
        plan = Plan(wide, end, (0.5, 3.0) if zoom else (0.0, 0.0))
        settled = plan.move_s[1] + 0.2 if zoom else 0.3
        for index, shape in enumerate(regions):
            color = self._colors()[index % 3]
            plan.fills.append(Fill(shape.name, shape.polygons, color, settled))
            lon, lat = anchor_in(shape.polygons, end.bbox())
            plan.pins.append(Pin(shape.name, lon, lat, settled + 1.0))
        for index, place in enumerate(places):
            when = settled + 0.4 + 0.8 * index
            plan.places.append((place, when))
            plan.pins.append(Pin(place.name, place.lon, place.lat, when + 0.45))
        plan.route = spec.route and len(places) > 1
        plan.duration_s = settled + 0.4 + 0.8 * len(places) + 2.2
        return plan

    async def _add_detail(self, plan: Plan) -> None:
        """Cut the 10m data for the part of the world the camera comes close to."""
        if self._detail is None or not plan.sea:
            return
        boxes = []
        for number in range(int(plan.duration_s * FPS) + 1):
            view = _view_at(plan, number / FPS)
            if view.scale >= DETAIL_FROM:
                boxes.append(view.bbox())
        if not boxes:
            return
        plan.detail = await self._detail.countries(grow(bbox_union(boxes), 0.25))
        by_name = {shape.name: shape for shape in plan.detail}
        for fill in plan.fills:
            if fill.name in by_name:
                fill.detailed = by_name[fill.name].polygons
            else:  # a continent: its countries
                continent = [
                    s for s in plan.detail if s.continent and s.continent == fill.name
                ]
                fill.detailed = [p for s in continent for p in s.polygons] or None


def _view_at(plan: Plan, t: float) -> View:
    begin, finish = plan.move_s
    progress = 1.0 if finish <= begin else (t - begin) / (finish - begin)
    return between(plan.start, plan.end, max(0.0, min(1.0, progress)))


# --- Drawing ---


class _Projected:
    """A polygon's points in Mercator, worked out once: only the camera changes."""

    __slots__ = ("box", "rings")

    def __init__(self, polygon: Polygon) -> None:
        self.rings = [[mercator(lon, lat) for lon, lat in ring] for ring in polygon]
        xs = [x for x, _ in self.rings[0]]
        ys = [y for _, y in self.rings[0]]
        self.box = (min(xs), min(ys), max(xs), max(ys))


def _blend(a: Color, b: Color, amount: float) -> Color:
    return (
        round(a[0] + (b[0] - a[0]) * amount),
        round(a[1] + (b[1] - a[1]) * amount),
        round(a[2] + (b[2] - a[2]) * amount),
    )


class _Canvas:
    """One frame, drawn at SUPERSAMPLE times the output's size."""

    def __init__(self, view: View, background: Color) -> None:
        self.view = view
        self.k = SUPERSAMPLE
        self.size = (SIZE[0] * self.k, SIZE[1] * self.k)
        self.image = Image.new("RGB", self.size, background)
        self.draw = ImageDraw.Draw(self.image, "RGB")
        half = SIZE[0] / 2 / view.scale, SIZE[1] / 2 / view.scale
        self.visible = (
            view.cx - half[0], view.cy - half[1], view.cx + half[0], view.cy + half[1],
        )  # fmt: skip

    def points(self, ring: list[tuple[float, float]]) -> list[tuple[float, float]]:
        scale = self.view.scale * self.k
        cx, cy = self.view.cx, self.view.cy
        mx, my = self.size[0] / 2, self.size[1] / 2
        return [((x - cx) * scale + mx, my - (y - cy) * scale) for x, y in ring]

    def shows(self, projected: _Projected) -> bool:
        box, view = projected.box, self.visible
        return not (
            box[2] < view[0] or box[0] > view[2] or box[3] < view[1] or box[1] > view[3]
        )

    def polygon(
        self,
        projected: _Projected,
        fill: Color | None,
        outline: Color | None = None,
        width: float = 1.4,
    ) -> None:
        if not self.shows(projected):
            return
        if fill is not None:
            self._fill(projected, fill)
        if outline is not None:
            line = round(width * self.k)
            for ring in projected.rings:
                points = self.points(ring)
                self.draw.line(
                    [*points, points[0]], fill=outline, width=line, joint="curve"
                )

    def _fill(self, projected: _Projected, fill: Color) -> None:
        outer = self.points(projected.rings[0])
        if len(projected.rings) == 1:
            self.draw.polygon(outer, fill=fill)
            return
        # Holes show what is under them, so they are cut out with a mask, not painted.
        left = max(0, math.floor(min(x for x, _ in outer)))
        top = max(0, math.floor(min(y for _, y in outer)))
        right = min(self.size[0], math.ceil(max(x for x, _ in outer)))
        bottom = min(self.size[1], math.ceil(max(y for _, y in outer)))
        if right <= left or bottom <= top:
            return
        mask = Image.new("L", (right - left, bottom - top), 0)
        brush = ImageDraw.Draw(mask)
        brush.polygon([(x - left, y - top) for x, y in outer], fill=255)
        for hole in projected.rings[1:]:
            brush.polygon([(x - left, y - top) for x, y in self.points(hole)], fill=0)
        self.image.paste(fill, (left, top, right, bottom), mask)

    def finish(self) -> Image.Image:
        """Averaged down: every output pixel is the mean of a 3x3 block."""
        return self.image.resize(SIZE, Image.Resampling.BOX)


class MapRenderer:
    def __init__(
        self, geo: GeoData, detail: Detail | None, style: MapStyle | None = None
    ) -> None:
        self._planner = MapPlanner(geo, detail, style)
        self._style = style or MapStyle()

    async def render(
        self, spec: MapSpec, duration_s: float, target: Path, audio: Path | None = None
    ) -> Rendered:
        """A video of the map (about `duration_s`, longer if the animation needs it), or,
        for a target ending in .png, its final frame."""
        ffmpeg.require()
        plan = await self._planner.plan(spec, duration_s)
        if target.suffix == ".png":
            await asyncio.to_thread(self._final, plan, target)
        else:
            await asyncio.to_thread(self._video, plan, target)
        labels = tuple(
            Label(
                text=pin.text,
                x=min(
                    0.95, max(0.05, to_screen(pin.lon, pin.lat, plan.end)[0] / SIZE[0])
                ),
                y=min(
                    0.95, max(0.05, to_screen(pin.lon, pin.lat, plan.end)[1] / SIZE[1])
                ),
                start_s=pin.start_s,
            )
            for pin in plan.pins
        )
        return Rendered(labels, plan.credit, plan.areas_km2)

    # -- video --

    def _video(self, plan: Plan, target: Path) -> None:
        frames = int(plan.duration_s * FPS)
        ffmpeg.encode_frames(
            (self._frame(plan, number / FPS) for number in range(frames)),
            SIZE, FPS, None, target,
        )  # fmt: skip

    def _final(self, plan: Plan, target: Path) -> None:
        self._frame_image(plan, plan.duration_s).save(target)

    def _frame(self, plan: Plan, t: float) -> bytes:
        return self._frame_image(plan, t).tobytes()

    # -- one frame --

    @staticmethod
    def _projected(plan: Plan, polygons: list[Polygon]) -> list["_Projected"]:
        found = []
        for polygon in polygons:
            key = id(polygon)
            if key not in plan.projections:
                plan.projections[key] = _Projected(polygon)
            found.append(plan.projections[key])
        return found

    def _layer(self, plan: Plan, view: View, detailed: bool, t: float) -> Image.Image:
        """The land at this camera, from the 110m or the 10m data."""
        style = self._style
        canvas = _Canvas(view, style.ocean if plan.sea else style.plain)
        shapes = plan.detail if detailed and plan.detail else plan.base
        land = style.land
        outline = style.border
        if not plan.sea:
            keep = 1 - ease((view.scale - LAND_FADE[0]) / (LAND_FADE[1] - LAND_FADE[0]))
            land = _blend(style.plain, style.land, keep)
            outline = _blend(style.plain, style.border, keep)
        for shape in shapes:
            for polygon in self._projected(plan, shape.polygons):
                canvas.polygon(polygon, land, outline)
        for fill in plan.fills:
            amount = span(t, fill.start_s, fill.fade_s)
            if fill.by_zoom:
                low, high = fill.by_zoom
                amount = max(amount, ease((view.scale - low) / (high - low)))
            if not amount:
                continue
            polygons = fill.detailed if detailed and fill.detailed else fill.polygons
            color = _blend(land if plan.sea else style.plain, fill.color, 0.85 * amount)
            edge = _blend(outline, (255, 255, 255), 0.5 + 0.5 * amount)
            glow = 1.0 + 0.9 * pulse(t - fill.start_s, 2.4) * amount
            for polygon in self._projected(plan, polygons):
                canvas.polygon(polygon, color, edge, width=1.6 * glow)
        self._decorate(canvas, plan, t)
        return canvas.finish()

    def _decorate(self, canvas: _Canvas, plan: Plan, t: float) -> None:
        style = self._style
        k = canvas.k
        pins = [(place, when) for place, when in plan.places]
        if plan.route:
            for (a, _), (b, when) in itertools.pairwise(pins):
                progress = span(t, when - 0.5, 0.6)
                if not progress:
                    continue
                (ax, ay), (bx, by) = self._xy(canvas, a), self._xy(canvas, b)
                end = (ax + (bx - ax) * progress, ay + (by - ay) * progress)
                canvas.draw.line(
                    [(ax, ay), end], fill=style.route, width=round(2.2 * k)
                )
        for place, when in pins:
            appear = span(t, when, 0.4)
            if not appear:
                continue
            x, y = self._xy(canvas, place)
            ring = 14 + 16 * pulse(t - when, 1.8)
            radius = round(10 * k * appear)
            canvas.draw.ellipse(
                (x - radius, y - radius, x + radius, y + radius),
                fill=style.accent,
                outline=(255, 255, 255),
                width=round(2 * k),
            )
            halo = round(ring * k * appear)
            canvas.draw.ellipse(
                (x - halo, y - halo, x + halo, y + halo),
                outline=style.accent,
                width=round(1.6 * k),
            )
        if plan.slide:
            polygons, slide, begin, length = plan.slide
            moved = slide.apply(polygons, span(t, begin, length))
            overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            layer = ImageDraw.Draw(overlay, "RGBA")
            fade = span(t, begin - 0.5, 0.5)
            for polygon in moved:
                projected = _Projected(polygon)
                if not canvas.shows(projected):
                    continue
                outer = canvas.points(projected.rings[0])
                layer.polygon(outer, fill=(*style.slide, round(190 * fade)))
                layer.line(
                    [*outer, outer[0]],
                    fill=(255, 255, 255, round(255 * fade)),
                    width=round(2 * k),
                    joint="curve",
                )
            canvas.image.paste(overlay, (0, 0), overlay)

    def _xy(self, canvas: _Canvas, place: Place) -> tuple[float, float]:
        x, y = canvas.points([mercator(place.lon, place.lat)])[0]
        return x, y

    def _frame_image(self, plan: Plan, t: float) -> Image.Image:
        view = _view_at(plan, t)
        blend = ease((view.scale - DETAIL_FROM) / (DETAIL_FULL - DETAIL_FROM))
        if not plan.detail or blend <= 0:
            return self._layer(plan, view, False, t)
        detailed = self._layer(plan, view, True, t)
        if blend >= 1:
            return detailed
        coarse = self._layer(plan, view, False, t)
        return Image.blend(coarse, detailed, blend)


def frames_of(plan: Plan) -> Iterator[float]:
    for number in range(int(plan.duration_s * FPS)):
        yield number / FPS
