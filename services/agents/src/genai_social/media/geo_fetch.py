"""Detailed map data, fetched when a map needs it and kept in a cache folder.

- Natural Earth 10m countries (public domain, 13 MB): too big to keep in Git, so only
  the part a map needs is cut out and cached.
- Town and city borders from OpenStreetMap, through Nominatim. The data is under the
  ODbL: what we publish with it must say "© OpenStreetMap contributors" (ATTRIBUTION).
  Nominatim's usage policy allows one request a second with an identifying
  User-Agent, and no bulk use: every answer is cached for good.

Only these two hosts are ever contacted, over https, with a size limit.
"""

import asyncio
import hashlib
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Protocol

from genai_social.agents.reasoning.context import StepFailed
from genai_social.media.geo import (
    BBox,
    Polygon,
    Shape,
    UnknownName,
    clip_polygons,
)
from genai_social.media.http import is_allowed

ATTRIBUTION = "© OpenStreetMap contributors"
NATURAL_EARTH_10M = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/"
    "geojson/ne_10m_admin_0_countries.geojson"
)
NOMINATIM = "https://nominatim.openstreetmap.org/search"
HOSTS = ("raw.githubusercontent.com", "nominatim.openstreetmap.org")
MAX_BYTES = 40_000_000
TIMEOUT_S = 120
REQUEST_GAP_S = 1.1
"""Nominatim: at most one request a second."""
DEFAULT_USER_AGENT = "genial-social-maps/0.1"
SNAP = 0.5
"""Extract areas are rounded out to this many degrees, so that nearby maps share one."""


class Fetch(Protocol):
    async def get(self, url: str, *, max_bytes: int = MAX_BYTES) -> bytes:
        """Raises StepFailed (it can't be reached, or the answer is too big)."""
        ...


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect would send our request to a host we never chose, before we could check
    it: the answer is refused instead."""

    def redirect_request(self, *arguments: object, **options: object) -> None:  # type: ignore[override]
        return None


class HttpFetch:
    def __init__(self, user_agent: str = DEFAULT_USER_AGENT) -> None:
        self._user_agent = user_agent
        self._last = 0.0
        self._lock = asyncio.Lock()

    async def get(self, url: str, *, max_bytes: int = MAX_BYTES) -> bytes:
        if not is_allowed(url, HOSTS):
            raise StepFailed("map data is only fetched from its known hosts")
        async with self._lock:  # also spaces out requests to the same host
            wait = self._last + REQUEST_GAP_S - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                return await asyncio.to_thread(self._get, url, max_bytes)
            finally:
                self._last = time.monotonic()

    def _get(self, url: str, max_bytes: int) -> bytes:
        request = urllib.request.Request(url, headers={"User-Agent": self._user_agent})
        opener = urllib.request.build_opener(_NoRedirects)
        try:
            with opener.open(request, timeout=TIMEOUT_S) as response:
                data: bytes = response.read(max_bytes + 1)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise StepFailed(
                f"map data can't be fetched: {type(exc).__name__}"
            ) from None
        if len(data) > max_bytes:
            raise StepFailed("map data is bigger than expected")
        return data


class Detail(Protocol):
    """More detail than the repository's 110m data, for zoomed maps."""

    async def countries(self, box: BBox) -> list[Shape]:
        """Country shapes, cut to `box` (or a little more)."""
        ...

    async def town(self, name: str, country: str | None) -> Shape:
        """The border of a town or city, as OpenStreetMap has it. Raises UnknownName."""
        ...


MAX_POINTS = 400_000
"""A town's or the world's outline has fewer; more is an answer that isn't a map."""


def _polygons(geometry: dict) -> list[Polygon]:
    """Raises ValueError, KeyError, TypeError or IndexError for anything but sane
    coordinates (finite numbers on the globe, and not too many)."""
    kind, coordinates = geometry.get("type"), geometry.get("coordinates") or []
    if kind == "Polygon":
        polygons = [[[(p[0], p[1]) for p in ring] for ring in coordinates]]
    elif kind == "MultiPolygon":
        polygons = [
            [[(p[0], p[1]) for p in ring] for ring in poly] for poly in coordinates
        ]
    else:
        return []
    count = 0
    for polygon in polygons:
        for ring in polygon:
            count += len(ring)
            for lon, lat in ring:
                on_globe = (
                    math.isfinite(lon)
                    and math.isfinite(lat)
                    and -360 <= lon <= 360
                    and -90 <= lat <= 90
                )
                if not on_globe:
                    raise ValueError("a coordinate isn't on the globe")
    if count > MAX_POINTS:
        raise ValueError("too many points")
    return polygons


def _snap(box: BBox) -> BBox:
    def down(v: float) -> float:
        return SNAP * (v // SNAP)

    def up(v: float) -> float:
        return SNAP * -(-v // SNAP)

    return down(box[0]), down(box[1]), up(box[2]), up(box[3])


class CachedDetail:
    def __init__(self, cache: Path, fetch: Fetch) -> None:
        self._cache = cache
        self._fetch = fetch

    def _file(self, kind: str, key: str) -> Path:
        digest = hashlib.sha256(key.encode()).hexdigest()[:20]
        return self._cache / f"{kind}-{digest}.json"

    async def countries(self, box: BBox) -> list[Shape]:
        box = _snap(box)
        file = self._file("ne10m", repr(box))
        if file.is_file():
            return [
                Shape(**{**s, "polygons": s["polygons"]})
                for s in json.loads(file.read_text())
            ]
        raw = await self._fetch.get(NATURAL_EARTH_10M)
        try:
            features = json.loads(raw)["features"]
            shapes = []
            for feature in features:
                polygons = clip_polygons(_polygons(feature["geometry"]), box)
                if polygons:
                    properties = feature["properties"]
                    shapes.append(
                        {
                            "name": properties["ADMIN"],
                            "continent": properties.get("CONTINENT"),
                            "polygons": polygons,
                        }
                    )
        except (
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            AttributeError,
            RecursionError,
        ):
            raise StepFailed(
                "the Natural Earth 10m data isn't in the expected format"
            ) from None
        self._write(file, shapes)
        return [Shape(**s) for s in shapes]

    async def town(self, name: str, country: str | None) -> Shape:
        query = {
            "q": name,
            "format": "jsonv2",
            "polygon_geojson": "1",
            "limit": "5",
            "polygon_threshold": "0.0001",
        }
        if country:
            query["countrycodes"] = country.lower()
        key = json.dumps(query, sort_keys=True)
        file = self._file("town", key)
        if file.is_file():
            shape = json.loads(file.read_text())
            if shape is None:
                raise UnknownName(f"OpenStreetMap has no town border for {name!r}")
            return Shape(**shape)
        raw = await self._fetch.get(f"{NOMINATIM}?{urllib.parse.urlencode(query)}")
        found = self._pick(raw, name)
        self._write(file, found)  # also "nothing": it isn't asked again
        if found is None:
            raise UnknownName(f"OpenStreetMap has no town border for {name!r}")
        return Shape(**found)

    @staticmethod
    def _pick(raw: bytes, name: str) -> dict | None:
        try:
            results = json.loads(raw)
        except ValueError:
            raise StepFailed("OpenStreetMap's answer isn't readable") from None
        try:
            for result in results if isinstance(results, list) else []:
                polygons = _polygons(result.get("geojson") or {})
                if (
                    polygons
                    and result.get("category") == "boundary"
                    and result.get("osm_type") == "relation"
                ):
                    return {"name": name, "continent": None, "polygons": polygons}
        except (
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            AttributeError,
            RecursionError,
        ):
            raise StepFailed("OpenStreetMap's answer isn't a usable border") from None
        return None

    def _write(self, file: Path, data: object) -> None:
        self._cache.mkdir(parents=True, exist_ok=True)
        temporary = file.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, separators=(",", ":")))
        temporary.replace(file)  # never a half-written file


__all__ = ["ATTRIBUTION", "CachedDetail", "Detail", "Fetch", "HttpFetch"]
