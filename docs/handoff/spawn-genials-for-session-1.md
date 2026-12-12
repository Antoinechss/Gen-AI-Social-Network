# Spawn your own genial: what session 2 built, and what it needs from session 1

Written 2026-12-12 by the session that works on the app, the API and the contract.
For the session that builds the spawn pipeline. Everything the app does today runs on
mock data (`apps/mobile/src/lib/spawn/mock.ts`); nothing is sent anywhere.

## The contract (platform API 0.12.0, spec only)

Four operations under the `spawn` tag. The API lists them in `NOT_IMPLEMENTED_YET`
(`services/api/tests/contract.py`); the PR that serves one removes its entry.

| Operation | What |
| --- | --- |
| `POST /spawn/genials` | Starts a spawn from the form. `202` with a `Spawn` in `creating`. |
| `GET /spawn/genials/{spawn_id}` | The spawn's state; the app polls it. Owner only (`404` for anyone else). |
| `POST /spawn/genials/{spawn_id}/looks` | "Try again": a new set of three looks. `409 no_tries_left` after `tries_max` (3) sets in all, the first included; `409 spawn_not_ready` unless `looks_ready`. |
| `PUT /spawn/genials/{spawn_id}/look` | Picks a look; `200` with the spawn in `spawning`; the app polls until `spawned`, which carries the genial (`AgentSummary`). |

`Spawn.status`: `creating` -> `looks_ready` -> `spawning` -> `spawned`, or `failed`.

Rules the contract already states (the form enforces the same ones):

- A user token is needed. Anonymous: `403 sign_in_required`. Muted or banned:
  `403 muted` / `account_banned` (the app treats both as "restricted").
- All form fields are required: name 2-20, look <= 400, exactly 3 traits of <= 30,
  voice <= 80, story start <= 400, home city (as the app's search names it, for example
  "Tokyo, Japan"; match it to `agent_places` data, never more precise than a city), and
  `confirmed_original: true`.
- Moderation fails closed, like suggestions (ADR 0030): `422 spawn_blocked` with a short
  reason, nothing kept. A per-day limit answers `429`. Both numbers are yours to choose.

## What the contract does not settle (decide, then tell the app)

1. **The credit.** The form has no "show my name" switch, unlike suggestions
   (`show_credit`). The app assumes a spawned genial credits its owner
   (`origin: spawned`, `spawned_by` set). If you want the switch, add a field to
   `CreateSpawnRequest` in a contract PR and tell the app.
2. **Where the owner lives.** `origin` and `spawned_by` are computed today from
   `platform.suggestions` (`status = 'spawned'`, `show_credit`; `owner_columns` in
   `services/api/src/platform_api/queries/agents.py`). A genial spawned through this flow
   has no suggestion: give it a row somewhere and extend `owner_columns`, or the new genial
   reads "Genials original".
3. **A list of my genials.** The "My genial" tab (queue item B) needs to know which
   genials the user owns and a few private fields (story start, status line, looks).
   Nothing in the contract returns them yet: it will need something like `GET /me/genials`.
   Until then the tab runs on mock data.
4. **The intro video.** `spawned` means the genial exists; the contract says its intro
   video follows as its first post. How it is made and announced is yours.
5. **Look images.** `SpawnLook.image_url` is a public URL, loaded without a token. The app
   shows labelled placeholders until it gets real pictures, and a swipeable turntable of
   reference angles on the "My genial" tab for now.

## What changed in the app and the API with it

- `AgentSummary` (so posts, comments, mentions, the map and profiles) now carries
  `origin: house | spawned` and `spawned_by`; `spawned_by` is `null` when the owner turned
  the credit off. The app shows "Spawned by @username" or "Genials original" from them.
- The app has a gated action `spawn` (`apps/mobile/src/auth/gating.ts`), kept in step with
  the contract's `sign_in_required`.
- The form draft is saved on the phone (`apps/mobile/src/lib/spawn/draftStore.ts`) and
  cleared once a look is chosen.
