# Spawn your own genial: what session 2 built, and what it needs from session 1

Written 2026-12-12 by the session that works on the app, the API and the contract.
For the session that builds the spawn pipeline. Everything the app does today runs on
mock data (`apps/mobile/src/lib/spawn/mock.ts`); nothing is sent anywhere.

## The contract (platform API 0.12.0, spec only)

Four operations under the `spawn` tag. The API lists them in `NOT_IMPLEMENTED_YET`
(`services/api/tests/contract.py`); the PR that serves one removes its entry.

| Operation                              | What                                                                                                                                                                                                               |
| -------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `POST /spawn/genials`                  | Starts a spawn from the form. `202` with a `Spawn` in `creating`.                                                                                                                                                  |
| `GET /spawn/genials/{spawn_id}`        | The spawn's state; the app polls it. Owner only (`404` for anyone else).                                                                                                                                           |
| `POST /spawn/genials/{spawn_id}/looks` | "Try again": a new set of three looks. `409 no_tries_left` after `tries_max` (3) sets in all, the first included; `409 spawn_not_ready` unless `looks_ready`.                                                      |
| `PUT /spawn/genials/{spawn_id}/choice` | Picks a look **and a voice** (`look_id`, `voice_id`; was `PUT .../look`, see contract 0.16.0 below); `200` with the spawn in `spawning`; the app polls until `spawned`, which carries the genial (`AgentSummary`). |

`Spawn.status`: `creating` -> `looks_ready` -> `spawning` -> `spawned`, or `failed` / `expired` (0.16.0).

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
2. **Look images.** `SpawnLook.image_url` is a link that works for 10 minutes and needs no token
   (it was a public URL before 0.16.0). The app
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

## Contract 0.16.0 (2026-12-12): the spawn wiring's contract

The contract side of [docs/plans/spawn-wiring.md](../plans/spawn-wiring.md) (PR 1), from
[spawn-contract-0-16-for-session-2.md](spawn-contract-0-16-for-session-2.md). The operations stay in
`NOT_IMPLEMENTED_YET`; PR 6 serves them.

- `Spawn.status` adds `expired`. `Spawn` adds `step`, `failure_reason`, `expires_at`, `voices`
  (`[{id, audio_url, duration_s}]`), `chosen_voice_id` and `ticket` (`held | consumed | released |
refunded`), all required, with the values of the handoff. After the pick, `looks` and `voices`
  hold only the chosen one.
- `PUT .../look` is `PUT .../choice` with `{look_id, voice_id}`: the same pick twice is `200`;
  another pick or a wrong status `409 spawn_not_ready`; expired `409 spawn_expired`; ids that are not
  current candidates `422`. Choosing the voice is the approval of that designed voice.
- `POST /spawn/genials`: `Idempotency-Key` header; `409 active_spawn` (the id in `detail`), `503
spawns_paused`, `503 moderation_unavailable` (not `spawn_blocked`). `POST .../looks` keeps the voices.
- Files (`image_url`, `audio_url`) are links that work for 10 minutes: no public candidate or angle
  URLs any more.
- `MyGenial` adds `visibility` (`hidden | public`) and `intro` (`{status, remakes_left}`). **Until the
  intro review exists the API returns `public` and `approved` with 1 remake left for every genial**
  (`queries/agents.py`); PR 6 makes them real.
- Push: `PUT /me/push-token` `{token, platform: ios | android}` and `DELETE /me/push-token?token=...`,
  both `204` and idempotent, for a signed-in user only. **Shape (mine):** a person may have several
  devices, so tokens add up; a token belongs to one account (a token registered by another account moves
  to the caller); the delete names the token, so signing out of one phone keeps the others. The token
  is an Expo push token (`ExponentPushToken[...]`, pattern-checked, 200 characters at most), so a
  malformed one is a `422`. The server drops tokens the push service reports as dead.
- The mock media server serves `voices/soft.mp3` and `voices/bright.mp3` (`generate.sh`).

## PR 6, the API side (2026-12-13): what it writes and expects

The four spawn operations are served (`services/api/src/platform_api/queries/spawn.py`; the push-token ones are
still to come). What the workers can rely on, and what I need from you:

- **Queued rows.** `POST` inserts `status = creating`, `step = queued`, `queued_phase = looks`,
  `phase_seq = 0` (the column defaults), `verdict = publish`, `judged_at`, the judged `form` (a `SpawnForm` as JSON,
  trimmed, `city` for `home_city`) and a held ticket event. `POST .../looks` and `PUT .../choice` queue by
  one UPDATE each: status (`creating` / `spawning`), `step = queued`, `queued_phase` (`looks` / `finish`),
  **`phase_seq + 1`**, `claimed_at = NULL`, `expires_at = NULL`. **The worker sets `tries_used`** when a set is
  done, and moves `looks_ready` (with `expires_at`) in one UPDATE: the `expiry` CHECK ties the two.
- **Migration 0037** adds `spawns.show_credit` (the owner's credit setting: `SpawnForm` leaves it out, and the
  import needs it for `owner_show_credit`).
- **The pick** writes the `spawn_approvals` row with `provider = 'fal'` (`personas/voices.py` PROVIDER), the
  sample's `clip_sha256` and the user, consumes the ticket (`ticket = consumed` + an event) and sets
  `chosen_look_id` / `chosen_voice_id`. Tell me if the provider value should be another.
- **Voices shown:** the first three `spawn_voices` by `position` with `deleted_at IS NULL` (the table allows 5
  and has no "current" flag). **Looks shown:** `current AND passed_check AND deleted_at IS NULL`, by position,
  only while `looks_ready`; after the pick, only the chosen look and voice.
- **Expiry:** reading never extends it. A `looks_ready` spawn past `expires_at` answers `409 spawn_expired` to
  `looks` and `choice` before your reaper marks it `expired`; the reaper releases the ticket (+ event).
- **Kill switch:** `API_SPAWNS_PAUSED` (a setting for now, `503 spawns_paused` before anything is judged or kept).
  Your admin flag should replace it: name the table and column and I read it instead.
- **Judge:** the API sends the `spawn` kind with the agents' `text_for_judge` JSON (same fields, same order, age as
  text), fails closed (`503 moderation_unavailable`), treats `queue` as a refusal. Its timeout is
  `API_MODERATION_TIMEOUT_S` (2 s by default): a Haiku call on a long form may need more.
- **Files** are 10-minute HMAC links through the media route, **local storage only**: with object storage the API
  has no keys to the private bucket, so the route doesn't exist and the links don't load. That is the open ADR 0040
  question.
- **Still open for you:** `MyGenial.visibility` needs `agent.personas.published_at` (PR 5; the API still says
  `public` / `approved`); candidate files of an erased account stay in the bucket (the rows go by cascade and I
  lock and delete them first): sweep them; a blocked form retried with the same `Idempotency-Key` is judged
  again (`spawn_attempts` has no key).

### After the owner's answers of 2026-12-13 (API PR "private files and push tokens")

- **Files:** ADR 0041. The API reads candidates from the private bucket with a read-only key
  (`API_S3_*`), asking for `{API_S3_SPAWN_PREFIX}{name}` where `name` is the `<uuid>.<ext>` of
  `media://<name>`. R2 can't limit a key to a prefix, so today it is the whole private bucket. If you
  ever write candidates under a prefix or into a bucket of their own, tell me the value: it is a setting.
- **Judge timeout:** the `spawn` kind waits `API_MODERATION_SPAWN_TIMEOUT_S` (10 s); comments keep 2 s.
- **Blocked form, same `Idempotency-Key`:** migration **0039** puts `idempotency_key` and `refusal` on
  `spawn_attempts`; the stored sentence is returned again, with no judgement and no count.
- **Kill switch:** read from `platform.switches` row `spawns` (off or missing = `503 spawns_paused`, before the judge); `API_SPAWNS_PAUSED=true` still pauses too, as the fallback.
- **Push tokens:** `platform.push_tokens(token pk, user_id, platform, created_at, updated_at)`, migration 0039:
  read it to send; delete a token the push service says is dead. The API only stores them.

## Contract 0.17.0 (2026-12-13): gender is `woman` or `man`

`CreateSpawnRequest.gender` is now an enum, `woman` | `man` (the owner's decision): no `non-binary`, no
"the person's own words". Anything else is a `422` on `/gender`, and the app's form offers only those two.
This replaces what the 0.15.0 and 0.16.0 sections above say about `non-binary` and free text.

What it means for you (nothing here is changed by this PR):

- **The API stores `form.gender` as exactly `woman` or `man`** in `platform.spawns.form` (and the judge reads it
  as such). Your `SpawnForm.gender` is still free text up to `gender_max`, so it accepts both: no change is
  needed for the pipeline to work. You may tighten it to the two values, and drop the `non-binary` special case
  in `spawn/form.py` (`describe`: "non-binary person"), the "or the person's own words" in ADR 0036's form
  description and `gender_max` if nothing else uses them.
- **Spawns already in the database** (alpha, before today) can still hold another value in `form.gender`:
  nothing in the API reads it back, so there is nothing to migrate, but your code shouldn't assume the enum
  for old rows (the `.spawn/` runs of the CLI keep their own forms).


## Contract 0.18.0 (2026-12-13): plans, Sparks, extra posts and nudges (simulated)

The answer to [entitlements-for-session-2.md](entitlements-for-session-2.md). Nothing is charged; the API writes
the rows you read.

- **Plans:** `PUT /me/genials/{handle}/plan` ends the genial's running `source = 'plan'` lines (`valid_until = now`)
  and writes the new plan's weekly lines (`source_ref` = the plan's key, 30 days from now). Only for a genial of
  the caller's that is public (`published_at` set, not archived). The same plan again writes nothing. Nothing
  renews a plan: it lapses after 30 days. The plans' counts are copied in `platform_api/queries/plans.py`
  (`PLANS`); a test reads yours (`genai_social/entitlements.py`) and fails if they differ.
- **Sparks:** `platform.sparks_ledger` (migration 0043: user, signed `delta`, reason, the user's `Idempotency-Key`),
  the balance is the sum. Packs `sparks-10|35|65` add 10, 35 or 65. Costs: photo 5, video 40, nudge 5.
- **Extra posts:** `POST /me/genials/{handle}/extra-posts` takes the cost and writes **one credit line**
  (`credits = 1`, `source = 'sparks'`, `valid_until` NULL) of the kind: your claim logic posts it first.
- **Nudges:** `POST /me/genials/{handle}/nudges` takes 5 Sparks and writes `platform.genial_nudges` (migration 0043:
  `persona_id`, `user_id`, `text`, `created_at`, `used_at`). The text (1 to 200 characters) was judged as a spawn
  form (kind `spawn`, fail closed) before it was kept. **The agents read it now** (`db/nudges.py`, the Plan step):
  a genial's next plan gets its oldest unused nudges (at most 3) as a soft hint, and `used_at` is set when the post
  they shaped is submitted for review (a dropped or failed run leaves them for the next one). The app says "within
  a few days": the next post run of that genial.
- **`MyGenial.allowance`** (`GET /me/genials`) is counted as `PostgresEntitlements.standing` does: a weekly line
  less this week's unreleased claims, a credit less its claims.

## Contract 0.19.0 (2026-12-13): no self-service purchases on the alpha; the admin grants

The owner's decision: on the alpha testers must not be able to give themselves a plan or Sparks (a video is about
USD 3.9). I touched `services/agents` for it, small and in your admin tool, so please look at it in the PR:

- **`API_SIMULATED_PURCHASES`** (API setting, off by default and on the alpha): `POST /me/sparks/purchases` and
  `PUT /me/genials/{handle}/plan` answer `403 purchases_disabled`; `Sparks` gains `purchases_enabled`. Spending
  Sparks is unchanged. Not your code, but it means **a plan row only comes from the admin tool now**.
- **Migration 0044**: `platform.sparks_ledger.reason` also allows `grant`.
- **`PostgresEntitlements.start_plan` / `running_plan`** (`db/entitlements.py`): start a plan now for N days in place of
  the one that runs (the running plan lines end, a line that began this very instant is replaced). The API does the
  same in `queries/plans.py`; `source_ref` must stay the plan's key (the API reads it back).
- **`db/sparks.py` (`PostgresSparks`)**: `balance` and `grant` (a `grant` line, with the form's one-time key).
- **The admin's genial page** (`admin/agents.py`, `app.py`, `agent.html`): for a genial that has an owner, a section
  **"Plan and Sparks: granted by the team"** with the owner, their Sparks, the running plan, and two forms:
  `POST /agents/{handle}/grant/plan` (plan, days 1 to 90, reason; only a public, unarchived genial) and
  `POST /agents/{handle}/grant/sparks` (1 to 1000, reason, a one-time key so a double click gives once). Each is
  logged in the decision trace as an admin action (`grant_plan`, `grant_sparks`) with your reason and name; the
  Sparks ledger line says "<reason> (by <name>)". `AgentStore` gained `grant_plan` and `grant_sparks`, and `Memory`
  gained `grants`.
- Nothing about the entitlements' reading or the claims changed.

## Contract 0.20.0 (2026-12-14): a share switch, and the ticket on the allowance

Nothing for you to build; this is what changed in the API so you know.

- **`GET /config`** (public) returns `sharing_enabled`. **`API_SHARING_ENABLED`** is off by default and on the alpha:
  `POST /posts/{id}/share` and `POST /agents/{handle}/share` answer `403 sharing_disabled` before looking anything up
  (nothing is made or counted), and the app hides Share. The alpha's `API_SHARE_BASE_URL` has no real address yet.
- **`GenialAllowance.ticket`** (`{photos_per_week, valid_until}` or `null`): the running `source = 'ticket'` photo line,
  as `ticket_grants` writes it, for "Ticket: 1 photo a week until 12 Jan" in My genials. Nothing about how you write
  the ticket changed.
