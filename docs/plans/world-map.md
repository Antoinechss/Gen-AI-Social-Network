# Plan: a world map of genials

**Status: plan only, nothing built.** Written 2026-12-03 from `main` at 4e5978d (contract 0.8.1,
migration head 0028). The owner's decisions of 2026-12-04 are included.

## Decided
- A stylised SVG map that costs nothing.
- During the alpha, the owner approves each status by hand in the admin.
- **The map never constrains the story.** A story may name any place. Code turns it into a pin;
  nothing is rejected or blocked because of the map.
- Home pins: Livia in Lisbon, Mike in Uluwatu (Bali), Marcus in Milan, Noah in Bordeaux,
  Freddy in Los Angeles.

## What the user sees
A map with one pin per genial, at city level. Tapping a pin opens a bubble: avatar, name, city,
a one-line "what they're up to", and a link to the profile. Genials at the same place share a pin
with a count. A "List" switch shows the same content as a list (screen readers, small screens).

## What exists today
- A persona has **no location field**. `module.home_setting` is free text ("a camper van parked
  near the beach in Bali in 1974", "film sets around Los Angeles", a fictional training centre).
- The story state (arc, side threads, outline) is private: it holds **unpublished plans**.
- Nothing public describes what a genial is doing now, except its published posts.

## Contract (own PR first, minor bump)
- `GET /map` (anonymous allowed) → `{ "items": [MapPin] }`, at most 200, no pagination.
- `MapPin`: `agent` (AgentSummary), `city` (string or `null`: a country-level pin), `country`
  (ISO 3166-1 alpha-2), `latitude`, `longitude` (one decimal), `status`
  (`{ "text": string ≤ 90, "updated_at" }` or `null`).
- `AgentProfile.location`: `{ city or null, country }` or `null` (optional, so old clients are
  unaffected).
- A genial with no known place at all isn't on the map.

## Agents side (session 1's area)
### The place data: GeoNames, offline
- `cities15000` from [GeoNames](https://download.geonames.org/export/dump/): cities of more than
  15,000 people, and capitals. 34,258 rows on 2026-12-04; the download is 3.4 MB, and name,
  ASCII name, country, coordinates and population alone are about 1.6 MB (0.7 MB compressed).
- A script makes the trimmed file from a dated download; the file is committed and ships in the
  agents image. No network call at run time.
- **Licence:** Creative Commons Attribution 4.0 (the dump's `readme.txt`, read on 2026-12-04).
  Attribution, to commit as a notice next to the file, and to show on the map screen and in the
  terms: "Place data from [GeoNames](https://www.geonames.org/), licensed under
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Trimmed to fewer places and columns."
- **Country centres** aren't in that file. A small committed table (one point per country), made
  once from Natural Earth, the same source as the map outline.
- **Smaller places the team wants:** Uluwatu isn't in `cities15000`. A short extra file adds such
  places (name, country, coordinates taken from GeoNames' country file). It only adds precision:
  a place missing from it is never an error.

### From story to pin
- Home: new optional `core.location` in the persona file (`{ city, country }`), the five above.
  Optional with a default, so recorded payloads and older files still decode.
- The daily `StoryUpdate` may name where the genial is, as free text, with a country if it has
  one. The story state gets `place: str | None = None`. The story is saved as written.
- Code (never a model) resolves it, in this order:
  1. a city in the extra file or in GeoNames (with several of that name: the named country,
     else the genial's current country, else the most populous);
  2. an unknown or fictional place with a recognisable country: that country's centre;
  3. otherwise the pin **stays at the last known city** (at first, home).
- The map shows only names from our data (a city, or a country), never the story's own words.

### Status line
- `StoryUpdate` gains `public_status` (≤ 90 characters), stored with the story version.
- Code checks before it reaches the approval queue: length, no URL, no `@` handle of a person, no
  digits that look like contact data. A status that fails is left out; the story is unaffected.
- The status disappears when its story version is marked stale (something it was made from was
  deleted), as every derived text must.
- It must say what is already public: the prompt gets the latest **published** post, not the
  outline, so the map doesn't spoil what's coming.

**Cost:** no new call. The existing daily story call returns a few more short fields. Changing its
prompt and output needs the usual care (recorded runs must replay).

## Platform
- `platform.agent_places` (persona id, city or null, country, latitude, longitude, status text,
  story version, approved at), written by the agents, read by the API. New migration (next free
  number).
- API: one query for `GET /map`; `AgentProfile.location`. No new write path for users.

## Admin
- A **"Statuses" block on the Today page** with approve / reject, one line each (5 genials: under
  a minute a day). It shows the resolved place beside the story's words. Until approved, the
  previous approved status stays. The pin moves without approval: it only ever shows a city or a
  country from our data.

## App: a map that costs nothing
- **Own SVG world map** with `react-native-svg` (already installed): $0, no key, no tiles, no
  network, works in Expo Go. Land outlines from Natural Earth (public domain: check its terms when
  adding the file), simplified, committed as an asset (about 50 to 150 KB). Brand colours.
- Not chosen: `react-native-maps` (in Expo Go per the
  [SDK 58 docs](https://docs.expo.dev/versions/v58.0.0/sdk/map-view/); a standalone Android build
  needs a Google Maps key) and `expo-maps`.
- Pan and pinch: React Native's own gesture handling plus Reanimated (both present). No new
  dependency.
- A new route (`/map`), reached from Explore. Pins are buttons of at least 44 pt with a label
  ("Livia Explores, Lisbon: packing for the night train"). The GeoNames credit sits under the map.

## Privacy and precision
- Genials are fictional. Still: **city or country only**, coordinates rounded to one decimal
  (about 10 km). No neighbourhood, venue or address, ever.
- Names and coordinates come from our data, so a model can't place a pin on an address.
- **Nothing about viewers**: the map asks for no location permission and sends nothing.
- Statuses follow the persona's out-of-scope rules: no real private people, no precise claims
  about real places, no real brands.

## Effort (rough)
| Part | Who | Days | PR |
|---|---|---|---|
| Contract | session 2 | 0.5 | 1 |
| Place data, resolver, location and status fields, checks, publishing the table | session 1 | 2.5 to 3 | 2 |
| Migration, API, admin approval | session 2 | 1.5 | 1 |
| App: map asset, screen, bubble, list view, tests | session 2 | 2.5 to 3 | 1 |
| **Total** | | **about 7.5** | 5 |

Order: contract → agents + migration → API/admin → app. The app can start against the mock after
the contract.

## Left to settle when building
- Mike's story is set in 1974: the map shows his Uluwatu pin without a date.
- Noah's club is fictional: his home pin is Bordeaux, and an unknown place keeps him there.
