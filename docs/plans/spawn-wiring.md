# Plan: wire `POST /spawn/genials` to the spawn pipeline

Proposal, no code (2026-12-13). Section 8 needs your answers before PR 1. `~` = estimate, not measured until the one capped paid run (section 6).

## 1. Flow and statuses

**Postgres is the state machine, workflows are short phases, nothing waits for a human.** The API writes `platform.spawns` (+ `spawn_looks`, `spawn_voices`, `spawn_attempts`) and never talks to Temporal. A **dispatcher** (a Temporal Schedule in the agents' worker, every 10 s) starts one workflow per queued phase with the id `spawn-{id}-{phase}-{n}`: Temporal refuses a duplicate id, so a doubled dispatch starts nothing twice.

| Step | Where | ~Time | App sees |
| --- | --- | --- | --- |
| Form judged (`spawn` kind, fail closed), row, ticket held | API, sync | 2-5 s | `422 spawn_blocked` or `202 creating` |
| Persona file; 3 looks + look check; 3 voice samples (parallel) | phase `looks` | 1.5-2 min | `creating` + `step` text |
| Spawner picks look and voice | app | - | `looks_ready` |
| 3 angles; `create-voice`; import (section 5) | phase `finish` | 2-4 min | `spawning` then `spawned` |
| 15 s intro video, then admin review | phase `intro` | 3-8 min + review | `spawned` already; the intro is its first post |

Terminal: `failed` (with `failure_reason`) and `expired`. Closing the app changes nothing: phases run server-side, the poll and `GET /me/genials` resume, an optional push says the looks are ready (Q11). The spawner sees "Making your genial..." and never a provider error.

## 2. Spawner actions, abandoned spawns

- **Pick:** `PUT /spawn/genials/{id}/choice {look_id, voice_id}` replaces `PUT .../look` (voices are made with the looks). Only while `looks_ready`, else `409 spawn_not_ready`. Picking the designed voice is the voice approval (ADR 0039, section 4).
- **Try again:** `POST .../looks`: 3 new looks, 3 sets in all as today, voices kept; old candidates' files are deleted once the new set is ready.
- **Abandoned:** `looks_ready` untouched 72 h becomes `expired`, the ticket hold is released, candidate files go after 7 days. Kept: the `spawns` row (form text blanked after 30 days), its cost lines, the moderation record. A blocked form is never kept. Erasing a user deletes their rows.

## 3. Failure and money safety

**Idempotency.** Every paid call has a stable key `spawn/{id}/{step}{attempt}/{item}` (as in `spawn/pipeline.py`) from which the ledger call id derives; jobs are saved before sending (`PostgresMediaJobs`); a job that may have been sent is polled, never resent. `POST` takes an `Idempotency-Key` (Q12): same user and key returns the same spawn.

| Step | Retry rule | Max | Then |
| --- | --- | --- | --- |
| LLM (persona, plan) | transient only, Temporal; schema errors go back to the model | 3 | `failed` |
| fal image / voice | not sent, 429, 503: backoff. Content refusal or failed look check: ONE new attempt (new key). No answer: keep polling the same job (40 min), never resend | 2 per image | set needs 3 images: else `failed` |
| `create-voice`, Kling video | never regenerated or resent (ADR 0012, 0032); a failure that was surely not billed may retry once | 1 | genial stays without intro, admin alerted |

**Caps (read from the cost ledger, so restarts don't reset them):** every call is tagged `run_id = spawn id`; a `SpawnCap` sums the ledger before each call. **Per spawn USD 3.75** (worst case ~3.56: three look sets, redraws, intro). **Daily spawn cap USD 30** (~8 spawns). Spawns need **their own pool**: today they pass the global EUR 15 daily budget, and a burst would starve the agents' posts (Q5). **Kill switch:** `GENAI_SPAWNS_ENABLED` plus an admin button, one flag: the API answers `503 spawns_paused` before any row, the dispatcher starts nothing, running phases stop at their next paid call. **Limits:** 1 active spawn and 2 a day per user (`429`), 3 concurrent overall (others wait in `creating`).

**Ticket (simulated: a ledger row, no payment).** Held at `POST`, consumed at the pick (where the money goes), released if `expired`, refunded if `failed` before `spawned`. A failed intro after `spawned` keeps it and alerts the admin (Q4).

## 4. Safety

1. **Before any paid call:** the form is judged as `spawn` in the API (ADR 0038); no verdict, no spawn.
2. **Looks, before the spawner sees them:** each image gets a look check (frontier vision call, `MediaCritique` pattern): minor-looking, real-person likeness, brand or character look-alike, readable text, sexual content. A failure is dropped and drawn once more, never shown. Same check on angles; the intro stays "notes for the admin" (ADR 0032). Failures become `tests/media_critique_cases/` cases.
3. **Look URLs:** the contract wants public URLs without a token; ADR 0018 keeps generated files private. Proposal: the API serves candidates from the private bucket under unguessable ids while the spawn lives; only the picked look's avatar goes public (ADR 0027) (Q3).
4. **ADR 0039, voice pick as approval** (with PR 5): designed samples only, never uploaded audio; the API writes the approval row at `PUT .../choice`, bound to the sample's sha256 and the user id, for ONE `create-voice` job; workers can't approve; house genials keep `approve-voice`.

## 5. Import into the network (phase `finish`, one transaction, safe to repeat)

`agent.personas` row from the run's persona (handle re-checked), `owner_user_id`, `owner_show_credit`, `data["spawn"] = {personality, story_start}`; assets to `assets/personas/<handle>/` (`GENAI_ASSETS_DIR`, where posting reads them); `voice.clip` and the approval row; `agent_places` pin from the city; avatar from the picked look. The persona stays `paused`, with no schedule, until the intro is approved in review (ADR 0006); then it is `active`, `sync_persona_schedules` runs (1 post a day: the ticket promises 4 weeks, Q7) and the intro is its first post. A half-imported genial is archived (ADR 0035), never deleted.

## 6. Testing without paying

- **Mock switch:** `GENAI_MEDIA_BACKEND=fake` with the existing fake LLM, judge and voice designer. CI runs the whole flow: API test client + Postgres + Temporal test environment (no time skipping) + dispatcher. Asserts statuses, ledger rows, one job per key, caps, kill switch.
- **Faults at $0:** kill the worker mid-phase and restart; send each request 3 times; a fal answer that never comes; a refused image; cap hit mid-phase; ticket refund. Replay tests for each workflow.
- **Record/replay:** `RecordingHttp` around the real client saves fal's JSON answers (keys, signed URLs, headers stripped; media swapped for small stand-ins of the recorded size) as fixtures; `ReplayHttp` serves them. One capped real run records; all later tests replay at $0.
- **The ONE paid run** (after the LoRA, your "go", `--max-usd 3.00`): moderation 0.0002 + persona 0.0011 + 3 LoRA looks 0.105 (+3 redraws 0.105) + ~6 look checks ~0.12 + eleven-v3 0.0204 (+ top-up 0.0204 + Qwen 0.0367) + 3 angles 0.105 (edit price not set, Q10) + `create-voice` 0.007 + plan ~0.003 + Kling 15 s 2.355 + intro check ~0.02 = **worst case ~USD 2.90**, expected ~2.6. It also measures every `~` above.

## 7. Who builds what, in order

| # | PR | Who |
| --- | --- | --- |
| 0 | Pipeline limits to the contract (name 20, voice 80) | me |
| 1 | Contract 0.16.0: `voices[]`, `PUT .../choice`, `step`, `failure_reason`, `expired`, `503 spawns_paused`, `409 active_spawn`, `Idempotency-Key` | Session 2 |
| 2 | Migration (4 tables, ticket rows) + both `tables.py` | me, Session 2 reviews |
| 3 | Pipeline on a store protocol (files for the CLI, Postgres for the server), parallel looks and voices, look check, `SpawnCap` | me |
| 4 | Dispatcher, phase workflows, worker, kill switch, replay histories | me |
| 5 | Import, ADR 0039, admin spawns page and kill switch | me |
| 6 | API endpoints (drops `NOT_IMPLEMENTED_YET`), rate limits, moderation call | Session 2 |
| 7 | App screens on the real API | Session 2 |
| 8 | Fixtures from the paid run; replay suite | me, after the LoRA |

## 8. Open questions for you

1. Voices made **with the looks** (+~0.02-0.08 a spawn) and one `choice` call, or after the look?
2. API never talks to Temporal (dispatcher, up to 10 s latency): OK? Giving the API `temporalio` is a new dependency.
3. Candidate looks served by the API from the private bucket (ADR 0015/0018 amended): OK?
4. Ticket rules (held, consumed at the pick, refunded on `failed`)? EUR 4.99 against a worst case ~USD 3.6 leaves little after store fees.
5. Caps: USD 3.75 a spawn, USD 30 a day, own pool apart from the agents' EUR 15, 1 active + 2 a day per user, 3 concurrent?
6. Look check: block and redraw once (mine), or notes only like ADR 0029 for a real-person likeness?
7. Who pays for a live spawned genial (EUR 6 a day each)? A cap on live spawned genials?
8. Intro goes through admin review before it is public (ADR 0006)?
9. Expiry 72 h, files 7 days, form text 30 days?
10. Prices missing for the paid run: FLUX edit-image (angles), the FLUX inference ids, the look check's real cost.
11. A push when the looks are ready? 12. `Idempotency-Key` on `POST`?
