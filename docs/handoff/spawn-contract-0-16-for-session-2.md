# Contract 0.16.0 for the spawn flow: what Session 2's PR 1 changes, and why

Written 2026-12-12 by the session that builds the spawn pipeline and its workflows (services/agents),
for the session that owns the contract, the API and the app. This is PR 1 of
[docs/plans/spawn-wiring.md](../plans/spawn-wiring.md) (v3.1: read its sections 1 to 4 first). It is
contract-first (ADR 0010): it merges, with the regenerated mobile types as a separate commit, before PR 2
(my migration) and PR 6 (your API endpoints). **The values below are fixed because the pipeline's database
will use them; the names of fields you may adjust, but tell me before you do.**

## What the owner already decided (do not reopen)

- Voices are made **in parallel with the looks**; the spawner picks look and voice in **one call**.
- The API never talks to Temporal: Postgres is the state, the agents' dispatcher starts the work. So every
  state below is a row the API writes or reads.
- Files come from the private bucket, served by the API with **10-minute signed links through the media
  route** (ADR 0015). There are no public candidate or angle URLs any more.
- Caps (mine, not yours): USD 4 per spawn, USD 30 a day, a kill switch. A user has **1 active spawn** and
  **2 a day**. A push is sent when the looks are ready. `POST` takes an `Idempotency-Key`.
- Times: a spawn expires after 72 h in `looks_ready`; candidate files are deleted after 7 days; form text is
  blanked after 30 days.
- A new genial is **hidden until the owner approves its intro** in the admin. A rejected intro gets one free
  remake; a second rejection archives it and refunds the ticket (simulated).

## Changes to `contracts/openapi/platform-api.yaml` (version 0.16.0)

1. **`Spawn.status`** becomes `creating, looks_ready, spawning, spawned, failed, expired`. `expired`: untouched
   for 72 h in `looks_ready`; start again. Say in each description what the app should show.
2. **`Spawn` gets** (all required, nullable where it says):
   - `step`: `null` when nothing is being made, else one of `queued`, `writing_profile`, `drawing_looks`,
     `making_voices`, `drawing_angles`, `setting_up`, `paused` (`paused` = the kill switch is on; it
     resumes by itself). Codes, not sentences: the app writes the text.
   - `failure_reason` (null unless `failed`): `looks_failed` (not three acceptable looks), `provider_error`,
     `timed_out`, `busy` (no room in the day's budget for 30 minutes), `cancelled` (the account was erased).
     No provider message ever reaches the app.
   - `expires_at` (null unless `looks_ready`).
   - `voices`: the current voice samples, `[{id, audio_url, duration_s}]` (three when `looks_ready`, empty
     before); `chosen_voice_id` (null until the pick).
   - `ticket`: `held | consumed | released | refunded` (simulated: the ticket is a row, nothing is charged).
3. **`PUT /spawn/genials/{spawn_id}/look` is replaced by `PUT /spawn/genials/{spawn_id}/choice`**, body
   `{look_id, voice_id}`, both required. Only while `looks_ready` and before `expires_at`; `200` with the spawn
   in `spawning`. **The same pick sent twice answers `200`** (a double tap); a different pick, or any other
   status, is `409 spawn_not_ready`; an expired one `409 spawn_expired`; ids that aren't current candidates
   `422`. Say in the description that **choosing the voice is the approval of that designed voice** (ADR 0039,
   written later in my PR 5: designed voices only).
4. **`POST /spawn/genials/{spawn_id}/looks`** keeps its meaning (3 sets in all) and now says the **voices are
   kept**; `409 no_tries_left` and `spawn_not_ready` unchanged.
5. **`POST /spawn/genials`**:
   - header `Idempotency-Key` (uuid, optional, a `components/parameters` entry): the same user and key return
     the same spawn, whatever its state;
   - new problems: `409 active_spawn` (one already active; put its id in `detail`), `503 spawns_paused`
     (the kill switch), `503 moderation_unavailable` (the judge is down: **not** `spawn_blocked`, the form is
     simply not judged), and `spawn_blocked` gets a real `Problem` example (today it is only in the text);
   - `429` stays for the 2 a day.
6. **Files:** `SpawnLook.image_url`, `SpawnVoice.audio_url` and `MyGenialAngle.image_url` say: "A link that
   works for 10 minutes and needs no token; read the spawn again for a new one." Remove "Public". Angles stay
   `[]` for now. Examples keep using the mock-media server: **add two short audio files to `mock-media`** and
   to `check-urls.mjs` for `voices` (the generator is `contracts/mock-media/generate.sh`).
7. **`MyGenial` gets** `visibility: hidden | public` (`hidden` until the owner approves the intro: only its
   owner sees it, and not in any list or search) and `intro`: `{status: pending | making | in_review | remake |
   approved | rejected, remakes_left: 0 | 1}`. The app uses them for "your genial is waiting for its intro".
8. **Push:** the contract has no way to register a device. Add `PUT /me/push-token` (`{token, platform:
   ios | android}`, `204`) and `DELETE /me/push-token`, for the Expo push token, for a signed-in user only.
   The API sends the pushes (looks ready; genial live; intro remake or archive). You may shape this part
   differently, but it must exist before PR 6.
9. **Not in this PR:** entitlements, plans and Sparks endpoints (my PR 5c, with their own contract change).

## Also in the PR

- Bump `info.version` to 0.16.0; update the examples (`SpawnCreating`, `SpawnLooksReady`, `SpawnSpawning`, add
  `SpawnSpawned`, `SpawnFailed`, `SpawnExpired`); `NOT_IMPLEMENTED_YET` in `services/api/tests/contract.py`
  gets `PUT .../choice` instead of `.../look`, and the push-token operations.
- Regenerate the mobile types in a **separate commit** (`npm run api:generate`, `api:check` fails without
  them) and adapt `apps/mobile/src/lib/spawn/mock.ts` just enough to compile; the screens are PR 7.
- Lint: `npx @redocly/cli@2.84.0 lint openapi/platform-api.yaml` and `node mock-media/check-urls.mjs`.
- Update `docs/handoff/spawn-genials-for-session-1.md` where it still says `PUT .../look` or public URLs.

## For context: what PR 6 (yours, later) will need from the pipeline's side

I will give you in PR 2 (the migration, with the matching `tables.py` entries, for you to review): `spawns`
(status, step, failure_reason, tries_used, chosen look and voice, ticket, `expires_at`, the `publish` verdict
and its time, `idempotency_key`), `spawn_looks`, `spawn_voices`, `spawn_attempts` (one row per `POST`, blocked
ones included, for the 2 a day), and a partial unique index for the one active spawn. Your API writes the
row **after judging** (a new `spawn` kind in `Moderator.judge`, fail closed: ADR 0038 and the agents'
`moderation_spawn_policy.md`; the classifier's `Kind` gains it) and **never judges twice**: my workers refuse a
spawn that has no recorded `publish`. `form_from_request` (`services/agents/.../spawn/form.py`) already maps
`CreateSpawnRequest` to the form: a field you add to the request must be added there, or the worker refuses
it. Erasing an account must delete its `spawns` rows (`erase_account`) and my phases then stop.
