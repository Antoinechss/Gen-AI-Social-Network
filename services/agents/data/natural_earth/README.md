# Natural Earth data

`countries.json` (country shapes) and `places.json` (cities) come from Natural Earth's
110m GeoJSON files, made by `scripts/build_map_data.py`. Natural Earth is in the public
domain: https://www.naturalearthdata.com/about/terms-of-use/. No attribution is required;
we credit it anyway in the docs.

Names are the ones Natural Earth uses (`ADMIN` for countries, `name` for cities). The map
renderer (`genai_social/media/geo.py`) only accepts these names, so a model can't make up a
place.

OpenStreetMap isn't used yet. If it is, its data is under the ODbL and needs attribution
("© OpenStreetMap contributors") on what we publish: put it behind the same `GeoData`
interface.
