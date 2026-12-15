"""Turns a place a story names into one of ours (docs/plans/world-map.md), offline, from
config/places/. Code only, never a model. Names and coordinates always come from our data,
never from the story's words, and are never more precise than a city."""

import gzip
import logging
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from genai_social.agents.llm_models import SERVICE_ROOT
from genai_social.places.place import Place

logger = logging.getLogger(__name__)

DATA = SERVICE_ROOT / "config" / "places"
ALIASES = {
    "uk": "GB",
    "great britain": "GB",
    "england": "GB",
    "scotland": "GB",
    "wales": "GB",
    "usa": "US",
    "america": "US",
    "holland": "NL",
}


@dataclass(frozen=True)
class _City:
    name: str
    country: str
    latitude: float
    longitude: float
    population: int


def normalize(name: str) -> str:
    """How names are compared: no case, no accents, no punctuation, one space between words
    ("São Paulo" and "sao  paulo" are the same, so are "L.A." and "l a")."""
    plain = unicodedata.normalize("NFKD", name)
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return " ".join(re.sub(r"[.\-’'`,]", " ", plain.casefold()).split())


_key = normalize


class Gazetteer:
    def __init__(self, folder: Path = DATA) -> None:
        self._countries: dict[str, Place] = {}
        self._country_names: dict[str, str] = dict(ALIASES)
        for line in (folder / "countries.tsv").read_text().splitlines():
            code, name, latitude, longitude, others = line.split("\t")
            self._countries[code] = Place(
                None, code, name, float(latitude), float(longitude)
            )
            for known in (name, *filter(None, others.split("|"))):
                self._country_names[_key(known)] = code
        self._cities: dict[str, list[_City]] = {}
        with gzip.open(folder / "cities.tsv.gz", "rt", encoding="utf-8") as lines:
            for line in lines:
                fields = line.rstrip("\n").split("\t")
                name, ascii_name, country, latitude, longitude, people, *rest = fields
                # The last column: the other names GeoNames knows a big city by (NYC, LA, Rio),
                # already in the form `normalize` makes.
                nicknames = rest[0].split("|") if rest and rest[0] else []
                city = _City(
                    name, country, float(latitude), float(longitude), int(people)
                )
                keys = {_key(name), _key(ascii_name or name), *nicknames}
                for key in keys:
                    self._cities.setdefault(key, []).append(city)
        self._extra: dict[str, list[_City]] = {}
        for line in (folder / "extra.tsv").read_text().splitlines():
            name, country, latitude, longitude, _ = line.split("\t")
            city = _City(name, country, float(latitude), float(longitude), 0)
            self._extra.setdefault(_key(name), []).append(city)

    def country_code(self, text: str | None) -> str | None:
        """A country's code from its name, or from a code written in capitals."""
        if not text:
            return None
        text = text.strip()
        if text in self._countries:
            return text
        return self._country_by_name(text)

    def _country_by_name(self, text: str) -> str | None:
        code = self._country_names.get(_key(text))
        return code if code in self._countries else None

    def resolve(
        self,
        place: str | None,
        country: str | None = None,
        current_country: str | None = None,
    ) -> Place | None:
        """A city of that name (with several: in the named country, else the current
        one, else the most populous); else the centre of a recognised country; else
        None, and the caller keeps the last place it knew."""
        parts = [p.strip() for p in (place or "").split(",") if p.strip()]
        code = self.country_code(country)
        if code is None and len(parts) > 1:
            code = self.country_code(parts[-1])
        # A lone word is a country by its name, never by its code: "LA" is Los Angeles.
        if (
            code is None
            and len(parts) == 1
            and (whole := self._country_by_name(parts[0]))
        ):
            return self._countries[whole]  # "Mexico", not a city of that name
        for name in (", ".join(parts), parts[0] if parts else ""):
            if found := self._city(name, code, current_country):
                return found
        fallback = self._countries.get(code) if code else None
        if fallback is not None and parts:
            logger.info(
                "place %r: no city found, the country %s is used",
                ", ".join(parts)[:60],
                fallback.country,
            )
        return fallback

    def _city(
        self, name: str, code: str | None, current_country: str | None
    ) -> Place | None:
        """The exact name first, then with "city" added or taken off ("New York city",
        "new york"); in each, our own small places before GeoNames', and of several cities the
        one in the named country, then in the current one, then the most populous."""
        key = _key(name)
        if not key:
            return None
        bare = key.removesuffix(" city") if key.endswith(" city") else f"{key} city"
        for variant in (key, bare):
            for table in (self._extra, self._cities):
                found = [
                    c
                    for c in table.get(variant, ())
                    if (code is None or c.country == code)
                    and c.country in self._countries
                ]
                if found:
                    best = max(
                        found,
                        key=lambda c: (c.country == current_country, c.population),
                    )
                    return Place(
                        best.name,
                        best.country,
                        self._countries[best.country].country_name,
                        best.latitude,
                        best.longitude,
                    )
        return None


@lru_cache(maxsize=1)
def gazetteer() -> Gazetteer:
    """Read once, when first needed."""
    return Gazetteer()
