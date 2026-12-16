"""The time zone a genial lives in, from its home city: the nearest zone of its country in the
tz database's table (config/places/zones.tab, public domain: country, coordinates, zone). No
model, no network. A spawned genial's active hours are LOCAL hours (ADR 0043)."""

import math
import re
from functools import lru_cache
from zoneinfo import ZoneInfo

from genai_social.agents.schemas.persona import Persona
from genai_social.places.gazetteer import DATA
from genai_social.places.place import Place
from genai_social.places.publish import home_of

TABLE = DATA / "zones.tab"
UTC_ZONE = "UTC"

_COORDINATES = re.compile(r"^([+-])(\d{4}|\d{6})([+-])(\d{5}|\d{7})$")


def _degrees(sign: str, digits: str, whole: int) -> float:
    degrees, rest = int(digits[:whole]), digits[whole:]
    minutes = int(rest[:2]) + (int(rest[2:]) / 60 if len(rest) > 2 else 0)
    return (degrees + minutes / 60) * (-1 if sign == "-" else 1)


@lru_cache
def _zones() -> dict[str, tuple[tuple[float, float, str], ...]]:
    found: dict[str, list[tuple[float, float, str]]] = {}
    for line in TABLE.read_text("utf-8").splitlines():
        if line.startswith("#") or not line.strip():
            continue
        country, coordinates, name = line.split("\t")[:3]
        if match := _COORDINATES.match(coordinates):
            latitude = _degrees(match[1], match[2], 2)
            longitude = _degrees(match[3], match[4], 3)
            found.setdefault(country, []).append((latitude, longitude, name))
    return {country: tuple(zones) for country, zones in found.items()}


def zone_of(place: Place) -> str | None:
    """The zone of the place: the nearest of its country's, None if the table has none."""
    candidates = _zones().get(place.country, ())
    if not candidates:
        return None
    shrink = math.cos(math.radians(place.latitude))

    def away(zone: tuple[float, float, str]) -> float:
        east = (zone[1] - place.longitude + 180) % 360 - 180
        return (zone[0] - place.latitude) ** 2 + (east * shrink) ** 2

    return min(candidates, key=away)[2]


def home_zone(persona: Persona) -> ZoneInfo:
    """Where the genial's day is: its home city's zone, UTC if it has no known home."""
    home = home_of(persona)
    return ZoneInfo((zone_of(home) if home else None) or UTC_ZONE)
