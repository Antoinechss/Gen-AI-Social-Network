# Place data

Used to turn the place a genial's story names into a pin (docs/plans/world-map.md). Nothing
is fetched at run time. Made on 2026-12-04 by `scripts/build_places.py`; the cities rebuilt on 2026-12-15
with their other names.

- `cities.tsv.gz`: name, ASCII name, country, latitude, longitude, population. From
  `cities15000` of GeoNames, trimmed to fewer columns, coordinates rounded to one decimal. The last column has the other names
  GeoNames gives a city of 100,000 people or more (NYC, LA, SF, Rio, Bombay...), in the form the lookup
  compares (no case, accents or punctuation; Latin letters only; the 20 shortest).
- `extra.tsv`: smaller places the team wants: name, country, latitude, longitude, GeoNames
  id. Taken from GeoNames' country files, written by hand.
- `countries.tsv`: code, name, latitude, longitude, other names. Codes and names from
  GeoNames' `countryInfo.txt`; the centre of each is Natural Earth's label point
  (`ne_50m_admin_0_countries`, v5.1.2).

## Licences and credit

Place data from [GeoNames](https://www.geonames.org/), licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Trimmed to fewer places and
columns.

Country centres made with [Natural Earth](https://www.naturalearthdata.com/) (public domain).
