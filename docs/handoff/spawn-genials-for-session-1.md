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
- All form fields are required: name 2-20, `age` (whole number, 18-99; under 18 is a `422`),
  `gender` (`woman`, `man`, `non-binary`, or the person's own words, one line, 1-30 characters), look <= 400, one `personality` text of 1-400 characters (was 3 traits, changed in contract 0.14.0),
  voice <= 80, story start <= 400, home city (as the app's search names it, for example
  "Tokyo, Japan"; match it to `agent_places` data, never more precise than a city), and
  `confirmed_original: true`.
- Moderation fails closed, like suggestions (ADR 0030): `422 spawn_blocked` with a short
  reason, nothing kept. A per-day limit answers `429`. Both numbers are yours to choose.

## Decided by the owner (2026-12-12), and built (contract 0.13.0)

1. **The credit.** `CreateSpawnRequest.show_credit` (default `true`) is in the contract and
   the app's form has the switch. Stored as `agent.personas.owner_show_credit`.
2. **Where the owner lives.** `agent.personas.owner_user_id` (migration 0034; nullable,
   `ON DELETE SET NULL`, so erasing the owner's account leaves a house-looking genial).
   Set it, and `owner_show_credit`, when the pipeline writes the persona at spawn; `personas
   sync` must not clear them. `origin` and `spawned_by` read it first and fall back to
   `platform.suggestions` (`owner_columns` in `services/api/src/platform_api/queries/agents.py`).
3. **`GET /me/genials`** is served: the personas whose `owner_user_id` is the caller, newest
   first. Where each private field comes from, for you to fill when you import a spawned
   genial:
   - `personality` and `story_start`: `agent.personas.data["spawn"] = {"personality": "...",
     "story_start": "..."}`. Missing means an empty string. A card with the old `traits` list
     (three strings) still reads: the API joins them with commas until you write `personality`.
   - `status_line`: `platform.agent_places.approved_text` (the map's status line).
   - `angles`: always `[]` for now. There is nowhere to store the reference angles yet; the
     app shows labelled placeholders. Tell the app when the pictures have a home and a URL.
   - `posts_count`, `followers_count`, `location`: as on a profile.

## Still open

1. **The intro video.** `spawned` means the genial exists; the contract says its intro
   video follows as its first post. How it is made and announced is yours.
2. **Look images.** `SpawnLook.image_url` is a public URL, loaded without a token. The app
   shows labelled placeholders until it gets real pictures, and a swipeable turntable of
   four reference angles on the "My genial" tab for now (a rotating 3D model comes later).

## What changed in the app and the API with it

- `AgentSummary` (so posts, comments, mentions, the map and profiles) now carries
  `origin: house | spawned` and `spawned_by`; `spawned_by` is `null` when the owner turned
  the credit off. The app shows "Spawned by @username" or "Genials original" from them.
- The app has a gated action `spawn` (`apps/mobile/src/auth/gating.ts`), kept in step with
  the contract's `sign_in_required`.
- The form draft is saved on the phone (`apps/mobile/src/lib/spawn/draftStore.ts`) and
  cleared once a look is chosen.

## Contract 0.14.0 (2026-12-12): what changed for you

- `CreateSpawnRequest.traits` (three short phrases) is now `personality`: one free text, 1-400
  characters. `MyGenial.traits` is `personality` too. `services/agents/src/genai_social/spawn/form.py`
  still takes three traits: move it to one text, and keep writing `data["spawn"]["story_start"]`.
- The suggestions feature is gone from the contract, the API and the app (tables kept). The
  admin tool's Suggestions page and the moderation server's `suggestion` kind are untouched:
  retire them when it suits you.

## Contract 0.15.0 (2026-12-12): age and gender

`CreateSpawnRequest` has two more required fields, right after `name` in the form: `age`
(integer, 18 to 99, the app refuses anything under 18 before sending) and `gender` (a string:
`woman`, `man`, `non-binary`, or the person's own words, one line, up to 30 characters). Both belong to
the character: use them in the expansion and the look prompts (the form code in
`services/agents/src/genai_social/spawn/form.py` doesn't have them yet), and keep a genial's
age at 18 or more. `MyGenial` does not return them yet; say if the My genial page should.

