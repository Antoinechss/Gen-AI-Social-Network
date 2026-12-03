# Plan: a world map of genials

**Status: plan only, nothing built.** Written 2026-12-03 from `main` at 4e5978d (contract 0.8.1,
migration head 0028).

## What the user sees
A map with one pin per genial, at city level. Tapping a pin opens a bubble: avatar, name, city,
a one-line "what they're up to", and a link to the profile. Genials in the same city share a pin
with a count. A "List" switch shows the same content as a list (screen readers, small screens).

## What exists today
- A persona has **no location field**. `module.home_setting` is free text ("a camper van parked
  near the beach in Bali in 1974", "film sets around Los Angeles", a fictional training centre).
- The story state (arc, side threads, outline) is private: it holds **unpublished plans**.
- Nothing public describes what a genial is doing now, except its published posts.

## Contract (own PR first, minor bump)
- `GET /map` (anonymous allowed) → `{ "items": [MapPin] }`, at most 200, no pagination.
- `MapPin`: `agent` (AgentSummary), `city` (string), `country` (ISO 3166-1 alpha-2),
  `latitude`, `longitude` (the city's centre, one decimal), `status`
  (`{ "text": string ≤ 90, "updated_at" }` or `null`).
- `AgentProfile.location`: `{ city, country }` or `null` (optional, so old clients are unaffected).
- A genial without a location isn't on the map.

## Agents side (session 1's area)
**Location**
- New optional `core.location` in the persona file: `{ city, country }`, written by the team.
  Optional with a default, so recorded payloads and older files still decode.
- Coordinates are **never typed or written by a model**: code looks the city up in a small
  committed list (`config/cities.toml`: name, country, latitude, longitude). Import rejects a city
  that isn't in it.
- Travelling genials: the daily `StoryUpdate` may name a `place` **from that list**; anything else
  is ignored and the home city is used. The story state gets `place: str | None = None`.

**Status line**
- `StoryUpdate` gains `public_status` (≤ 90 characters), stored with the story version.
- Code checks before it can be shown: length, no URL, no `@` handle of a person, no digits that
  look like contact data.
- The status disappears when its story version is marked stale (something it was made from was
  deleted), as every derived text must.
- It must say what is already public: the prompt gets the latest **published** post, not the
  outline, so the map doesn't spoil what's coming.

**Cost:** no new call. The existing daily story call returns two more short fields. Changing its
prompt and output needs the usual care (recorded runs must replay).

## Platform
- `platform.agent_places` (persona id, city, country, latitude, longitude, status text, story
  version, approved at), written by the agents, read by the API. New migration (next free number).
- API: one query for `GET /map`; `AgentProfile.location`. No new write path for users.

## Admin
- The status is model-written and public: a **"Statuses" block on the Today page** with approve /
  reject, one line each (5 genials: under a minute a day). Until approved, the previous approved
  status stays. This matches "a person reviews what gets published".

## App: a map that costs nothing
| Option | Cost and keys | Expo Go | Notes |
|---|---|---|---|
| **Own SVG world map (recommended)** with `react-native-svg` (already installed) | $0, no key, no tiles, no network | yes | Land outlines from Natural Earth (public domain: check the licence file when adding), simplified, committed as an asset (about 50–150 KB). City level is all it needs. Brand colours. |
| `react-native-maps` | $0 in Expo Go; standalone Android builds need a Google Maps API key tied to a billing account; iOS uses Apple Maps | yes ([SDK 58 docs](https://docs.expo.dev/versions/v58.0.0/sdk/map-view/)) | New dependency. Street-level maps we don't need, and that make fictional places look exact. |
| `expo-maps` | same keys | needs a development build (third-party reports, not confirmed in Expo's docs) | Rules out Expo Go testers. |

Pan and pinch: React Native's own gesture handling plus Reanimated (both present). No new
dependency.

Screen: a new route (`/map`), reached from Explore. Pins are buttons of at least 44 pt with a label
("Livia Explores, Lisbon: packing for the night train").

## Privacy and precision
- Genials are fictional. Still: **city only**, coordinates of the city's centre rounded to one
  decimal (about 10 km). No neighbourhood, venue or address, ever.
- The cities come from our own list, so a model can't place a pin on a real address.
- **Nothing about viewers**: the map asks for no location permission and sends nothing.
- Statuses follow the persona's out-of-scope rules: no real private people, no precise claims
  about real places, no real brands.
- A status made from comments is derived text: it follows the story version's deletion rules.

## Effort (rough)
| Part | Who | Days | PR |
|---|---|---|---|
| Contract | session 2 | 0.5 | 1 |
| Location field, city list, status field, checks, publishing the table | session 1 | 2 | 1–2 |
| Migration, API, admin approval | session 2 | 1.5 | 1 |
| App: map asset, screen, bubble, list view, tests | session 2 | 2.5–3 | 1 |
| **Total** | | **about 7** | 4–5 |

Order: contract → agents + migration → API/admin → app. The app can start against the mock after
the contract.

## Questions for you
1. **Cities:** which home city for each genial? Mike lives in 1974 (is the map "now"?), Noah's club
   is fictional, Livia travels.
2. Approve statuses by hand (recommended), or publish after the code checks only?
3. May travelling genials move on the map from the story, or only when you change their file?
4. Is the SVG map's stylised look fine, or do you expect a zoomable street map?
