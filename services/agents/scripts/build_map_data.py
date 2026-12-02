"""Make the map data in data/natural_earth/ from Natural Earth's 110m GeoJSON files.

Usage:
    uv run python scripts/build_map_data.py DOWNLOADS_FOLDER

DOWNLOADS_FOLDER holds ne_110m_admin_0_countries.geojson and
ne_110m_populated_places_simple.geojson, from
https://github.com/nvkelso/natural-earth-vector/tree/master/geojson (public domain:
https://www.naturalearthdata.com/about/terms-of-use/). The output keeps only names and
shapes, with coordinates rounded to 2 decimals (about 1 km), so that it stays small.
"""

import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "natural_earth"
DECIMALS = 2


def _round(value: object) -> object:
    if isinstance(value, list):
        return [_round(item) for item in value]
    if isinstance(value, float):
        return round(value, DECIMALS)
    return value


def polygons(geometry: dict) -> list:
    """Always a list of polygons, each a list of rings."""
    if geometry["type"] == "Polygon":
        return [_round(geometry["coordinates"])]
    return _round(geometry["coordinates"])  # type: ignore[return-value]


def main(source: Path) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    countries = json.loads((source / "ne_110m_admin_0_countries.geojson").read_text())
    names = [
        {
            "name": f["properties"]["ADMIN"],
            "continent": f["properties"]["CONTINENT"],
            "polygons": polygons(f["geometry"]),
        }
        for f in countries["features"]
    ]
    (OUT / "countries.json").write_text(
        json.dumps(names, separators=(",", ":"), ensure_ascii=False)
    )
    places = json.loads(
        (source / "ne_110m_populated_places_simple.geojson").read_text()
    )
    cities = [
        {
            "name": f["properties"]["name"],
            "country": f["properties"]["adm0name"],
            "lon": round(f["geometry"]["coordinates"][0], DECIMALS),
            "lat": round(f["geometry"]["coordinates"][1], DECIMALS),
        }
        for f in places["features"]
    ]
    (OUT / "places.json").write_text(
        json.dumps(cities, separators=(",", ":"), ensure_ascii=False)
    )
    print(f"{len(names)} countries, {len(cities)} places in {OUT}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
