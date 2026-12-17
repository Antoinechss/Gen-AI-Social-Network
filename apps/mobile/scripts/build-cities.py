"""Builds the home-city list of the spawn form, src/lib/spawn/cityData.json, from the place
data the server matches a home city against (services/agents/config/places, read only).

Run from apps/mobile, again whenever that data changes:

    uv run --project ../../services/agents python scripts/build-cities.py

Every city over 50,000 people is listed, shown and sent as "Name, Country", the form the
server takes. Cities with one name in one country make one entry (the server can only find
the largest of them). Every entry is also looked up with the server's own code, and the ones
it would pin on another city are counted and printed: that is the server's to fix.
"""

import gzip
import json
from pathlib import Path

from genai_social.places.gazetteer import DATA, gazetteer, normalize

OUTPUT = Path(__file__).resolve().parents[1] / "src" / "lib" / "spawn" / "cityData.json"
MIN_PEOPLE = 50_000


def main() -> None:
    lines = (DATA / "countries.tsv").read_text(encoding="utf-8").splitlines()
    countries = {line.split("\t")[0]: line.split("\t")[1] for line in lines}
    with gzip.open(DATA / "cities.tsv.gz", "rt", encoding="utf-8") as data:
        rows = [line.rstrip("\n").split("\t") for line in data]
    big = [r for r in rows if int(r[5]) > MIN_PEOPLE]
    # A country the server doesn't know can't be named, or pinned.
    unknown = sum(r[2] not in countries for r in big)
    # Largest first: the app ranks its matches by this order.
    rows = sorted(
        (r for r in big if r[2] in countries), key=lambda r: (-int(r[5]), r[0], r[2])
    )

    places = gazetteer()
    listed: dict[tuple[str, str], str] = {}
    elsewhere = []
    for full_name, ascii_name, code, _lat, _lon, _people, *others in rows:
        # A few names carry their province ("Mianzhu, Deyang, Sichuan").
        name = full_name.split(",")[0]
        if (name, code) in listed:
            continue
        nicknames = others[0].split("|") if others and others[0] else []
        keys = dict.fromkeys(
            key for key in (normalize(name), normalize(ascii_name), *nicknames) if key
        )
        listed[name, code] = "|".join(keys)
        found = places.resolve(f"{name}, {countries[code]}")
        if found is None or (found.city, found.country) != (full_name, code):
            elsewhere.append(
                f"{name}, {countries[code]} -> {found.city if found else None}"
            )

    used = sorted({code for _, code in listed})
    OUTPUT.write_text(
        json.dumps(
            {
                "source": "GeoNames, CC BY 4.0 (services/agents/config/places/NOTICE.md)",
                "countries": {code: countries[code] for code in used},
                "cities": "\n".join(
                    f"{name}\t{code}\t{keys}" for (name, code), keys in listed.items()
                ),
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"{len(listed)} cities listed ({len(rows) - len(listed)} namesakes merged)")
    print(f"{unknown} cities left out: their country isn't in countries.tsv")
    print(f"{len(elsewhere)} the server would pin on another city, the largest first:")
    print("\n".join(f"  {line}" for line in elsewhere[:15]))


if __name__ == "__main__":
    main()
