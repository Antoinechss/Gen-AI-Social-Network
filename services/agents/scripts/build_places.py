"""Make config/places/cities.tsv.gz and countries.tsv from downloaded files:

    uv run python scripts/build_places.py FOLDER

FOLDER has cities15000.zip and countryInfo.txt from
https://download.geonames.org/export/dump/ (CC BY 4.0) and
ne_50m_admin_0_countries.geojson from Natural Earth (public domain,
https://github.com/nvkelso/natural-earth-vector, v5.1.2). extra.tsv is written by hand.
"""

import gzip
import io
import json
import sys
import zipfile
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "config" / "places"


def cities(folder: Path) -> list[str]:
    with zipfile.ZipFile(folder / "cities15000.zip") as archive:
        text = archive.read("cities15000.txt").decode()
    rows = []
    for line in text.splitlines():
        field = line.split("\t")
        name, ascii_name, country = field[1], field[2], field[8]
        latitude, longitude = float(field[4]), float(field[5])
        rows.append(
            "\t".join(
                (
                    name,
                    "" if ascii_name == name else ascii_name,
                    country,
                    f"{latitude:.1f}",
                    f"{longitude:.1f}",
                    field[14],
                )
            )
        )
    return sorted(rows)


def countries(folder: Path) -> list[str]:
    """GeoNames' codes and names, with Natural Earth's label point as the centre, and
    the other names Natural Earth knows each country by."""
    shapes = json.loads((folder / "ne_50m_admin_0_countries.geojson").read_bytes())
    centres: dict[str, tuple[float, float, set[str]]] = {}
    for feature in shapes["features"]:
        p = feature["properties"]
        code = p["ISO_A2_EH"]
        if len(code) != 2 or not code.isalpha():
            continue
        names = {p["NAME"], p["NAME_EN"], p["ADMIN"], p["NAME_LONG"]}
        # Several shapes can share a code: the sovereign one has the code of its own.
        if code not in centres or p["ISO_A2"] == code:
            centres[code] = (p["LABEL_Y"], p["LABEL_X"], names)
    rows = []
    for line in (folder / "countryInfo.txt").read_text().splitlines():
        if line.startswith("#"):
            continue
        field = line.split("\t")
        code, name = field[0], field[4]
        if code not in centres:
            continue
        latitude, longitude, names = centres[code]
        others = "|".join(sorted(names - {name}))
        rows.append(f"{code}\t{name}\t{latitude:.1f}\t{longitude:.1f}\t{others}")
    return sorted(rows)


def main() -> None:
    folder = Path(sys.argv[1])
    packed = io.BytesIO()
    # No time in the header: the same input makes the same bytes.
    with gzip.GzipFile(fileobj=packed, mode="wb", mtime=0, filename="") as out:
        out.write(("\n".join(cities(folder)) + "\n").encode())
    (OUT / "cities.tsv.gz").write_bytes(packed.getvalue())
    (OUT / "countries.tsv").write_text("\n".join(countries(folder)) + "\n")


if __name__ == "__main__":
    main()
