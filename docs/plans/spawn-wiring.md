# Plan v2: wire `POST /spawn/genials` to the spawn pipeline

Proposal, no code (2026-12-12; v2 after the reviewer's pass). Answer section 8 before PR 1. `~` = estimate, measured only by the one capped paid run (section 6).

## 1. Flow and statuses

**Postgres is the state machine; workflows are short phases; nothing waits for a human.** The API writes `platform.spawns` (+ looks, voices, attempts) and never talks to Temporal. A **dispatcher** (Temporal Schedule, every 10 s, own on/off switch) claims a queued phase in the DB (`SKIP LOCKED`, `claimed_at`) and starts `spawn-{id}-{phase}-{n}`. The guard against double work is the claim plus the job keys, not Temporal's id rule. A **reaper** fails a spawn stuck in `creating`/`spawning` past 15/30 min: ticket refunded, slot freed.

| Step | Where | ~Time | App sees |
| --- | --- | --- | --- |
| Form judged (`spawn`, fail closed), row, ticket held | API | 2-5 s | `422 spawn_blocked`, `503 moderation_unavailable`, `202 creating` |
| Persona; 3 looks + checks; 3 voice samples (parallel) | phase `looks` | 1.5-2 min | `creating` + `step` text |
| Spawner picks look and voice | app | - | `looks_ready` |
| 3 angles + checks; `create-voice`; import | phase `finish` | 2-4 min | `spawning`, `spawned` |
| 15 s intro, then admin review | phase `intro` | 3-8 min + review | `spawned`; the intro is its first post |

Terminal: `failed` (+`failure_reason`), `expired`. Closing the app changes nothing (poll and `GET /me/genials` resume; optional push, Q11). Kill switch mid-spawn: "paused, we'll finish soon". The spawner never sees a provider error.

## 2. Spawner actions, abandoned spawns

- **Pick:** `PUT .../choice {look_id, voice_id}` replaces `PUT .../look`. One conditional update (`looks_ready AND expires_at > now`) with ticket consumption and voice approval; the same pick twice is `200`, another is `409`. Polling doesn't extend expiry.
- **Try again:** `POST .../looks`: 3 new looks (3 sets in all, voices kept); old files go when the new set is ready.
- **Abandoned:** 72 h untouched = `expired`, hold released, candidate files deleted after 7 days. Kept: the `spawns` row (form text blanked after 30 days), cost lines, the verdict. A blocked form is never kept.

## 3. Failure and money safety

**Idempotency.** Stable key `spawn/{id}/{step}{attempt}/{item}`; a redraw changes only its item (`.r1`). Ledger call id derives from it. Jobs are saved before sending in **spawn-owned tables** (`spawn_jobs`, `spawn_approvals`: a Postgres twin of `FileMediaJobs`), because `agent.media_jobs` and `agent.voice_approvals` need a persona row, which exists only after import. A job that may have been sent is polled, never resent. `POST` takes an `Idempotency-Key` (Q12).

| Step | Retry rule | Max | Then |
| --- | --- | --- | --- |
| LLM | transient only (Temporal); schema errors go back to the model | 3 | `failed` |
| fal image/voice | not sent/429/503: backoff. Refusal or failed check: ONE redraw. No answer: poll the same job 40 min, never resend | 2 per image | a set needs 3, else `failed` |
| `create-voice`, Kling | never regenerated or resent (ADR 0012, 0032); a surely-unbilled failure may retry once | 1 | genial without intro, admin alerted |

**Caps sit in the ledger's `reserve`, under its advisory lock** (`db/costs.py`), not in a sum taken before the call (parallel calls would all pass). This needs a `spawn_id` ledger column (the metering `run_id` is Temporal's) and a **separate spawn pool** in `check_limits`: spawn calls are excluded from the agents' EUR 15 daily and EUR 45 weekly media budgets (Costs page shows both). **USD 4.00 per spawn** (worst case ~3.8), **USD 30 a day** pool. **At the pick, the finish and intro worst case (~USD 2.6) is reserved**, so a spawner who picks never fails on a cap; if the pool can't hold it, the spawn waits, then `failed` + refund after 30 min. **Kill switch:** a DB flag + admin button: the API answers `503 spawns_paused` before any row, the dispatcher starts nothing, phases stop at their next paid call. **Limits** (DB-backed; `rate_limit.py` is per-minute, in memory): a partial unique index gives 1 active spawn per user (`409 active_spawn`), 2 a day (`429`, blocked forms count: each is a paid judge call), 3 concurrent overall.

**Ticket (simulated: a ledger row).** Held at `POST`, consumed at the pick, released on `expired`, refunded on `failed` before `spawned`; a failed intro after `spawned` keeps it and alerts the admin (Q4).

## 4. Safety

1. **Judge first:** the API judges with the `spawn` kind (`Moderator.judge` gains it, **fails closed**: an outage is `503`, not `spawn_blocked`) and stores the `publish` verdict; the worker refuses a spawn without one and doesn't judge twice.
2. **Look check** on every look and angle (frontier vision): minor-looking, real-person likeness, brand look-alike, readable text, sexual. Fail = one redraw, never shown; if the check can't run, nothing is shown. This is a second paid retry beyond ADR 0032: needs your OK (Q6), ADR 0040, and CLAUDE.md's retry and tier lists. Spawn steps stay out of Langfuse `CONTENT_STEPS`.
3. **Files the app loads:** the contract says public URLs; ADR 0018 says private. ADR 0040 (Q3): the API streams candidates (looks, voice samples) from the private bucket by unguessable id for the spawn's life; only the picked look's avatar goes public (ADR 0027); angles never do (contract's `angles[].image_url` changes).
4. **ADR 0039, voice pick = approval:** designed samples only. The API writes the approval into `spawn_approvals` at the pick, bound to the sample's sha256 and the user; the worker reads it and copies it to `agent.voice_approvals` at import. This changes ADR 0020 (still "Proposed") and both `CLAUDE.md` rules ("never give workers a way to approve"; API never writes `agent`): same PR. House genials keep `approve-voice`.

## 5. Import (phase `finish`)

- **Handle** reserved at draft time (unique on `spawns`), checked against `agent.personas` and `platform.users`.
- **Rows and files:** `agent.personas` (`owner_user_id`, `owner_show_credit`, `data["spawn"] = {personality, story_start}`), assets to `assets/personas/<handle>/` (**the alpha compose has no persistent assets volume**: PR 5 adds it), `voice.clip`, `agent_places` pin, avatar. Rows in one transaction; files under temporary names, renamed after commit; a failed import is retried whole.
- **Erasure mid-spawn:** every paid call and the import re-check the user; erasure cancels open phases and deletes the `spawns` rows; a spawned genial lives on ownerless (`SET NULL`). `erase_account` learns the new tables.
- **Hidden until reviewed:** `live_persona()` shows `paused` genials, so a new one would be public before any human saw it. Proposal: it also needs an approved first post (Q8); rejected or expired intro = archived (ADR 0035).
- **Cartoon posting doesn't exist** (ADR 0034). Schedules stay off for spawned genials until PR 5b; the admin's approval of the intro sets `active` and starts 1 post a day (the ticket promises 4 weeks: Q7).

## 6. Testing without paying

- **Mock switch:** `GENAI_MEDIA_BACKEND=fake` + the existing fake LLM, judge and voice designer: API client + Postgres + Temporal test environment + dispatcher in CI. Asserts statuses, one ledger row per key, caps, kill switch.
- **Faults at $0:** worker killed mid-phase; each request 3 times; double pick; expiry racing the pick; erasure mid-phase; fal answer that never comes; refused image; parallel calls at the cap; reaper; refund; no candidate served before its check; worker refusing a spawn with no verdict. API tests via `ContractClient`, `tests/test_concurrency.py`, workflow replay tests.
- **Record/replay:** `RecordingHttp` saves fal's JSON from one capped real run (keys, signed URLs stripped; media as small stand-ins); `ReplayHttp` serves it to every later test.
- **The ONE paid run** (after the LoRA, your "go"): moderation 0.0002 + persona 0.0011 + 3 LoRA looks 0.105 (+3 redraws 0.105) + ~6 checks ~0.12 + eleven-v3 0.0204 (+ top-up 0.0204 + Qwen 0.0367) + 3 angles 0.105 (+3 redraws 0.105; edit price unset, Q10) + ~6 checks ~0.12 + `create-voice` 0.007 + plan ~0.003 + Kling 15 s 2.355 + intro check ~0.02 = **worst case ~USD 3.1**; `--max-usd 3.25`, expected ~2.6.

## 7. Who builds what, in order

| # | PR | Who |
| --- | --- | --- |
| 0 | Form limits to the contract: **#307** | me |
| 1 | Contract 0.16.0 + types in one PR: `voices[]`, `PUT .../choice`, `step`, `failure_reason`, `expired`, `503`s, `409 active_spawn`, `Idempotency-Key`, angle URLs | Session 2 |
| 2 | Migration: spawn tables, jobs, approvals, tickets, ledger `spawn_id`, both `tables.py` | me, S2 reviews |
| 3a | Spawn pool in `reserve`, Costs page, parallel-call cap tests | me |
| 3b | Pipeline on a store protocol (files / Postgres, uuid ids), parallel looks and voices, look check, ADR 0040 | me |
| 4 | Dispatcher, reaper, phase workflows, kill switch, replay histories | me |
| 5 | Import, ADR 0039, `live_persona()`, assets volume, admin spawns page | me |
| 5b | Cartoon posting; schedules on intro approval | me |
| 6 | API endpoints, DB rate limits, `spawn` moderation kind, erasure | Session 2 |
| 7 | App screens | Session 2 |
| 8 | Fixtures from the paid run; replay suite | me |

## 8. Open questions for you

1. Voices made **with the looks** (+~0.02-0.08) and one `choice` call, or after the look?
2. The API never talks to Temporal (dispatcher, up to 10 s latency): OK? `temporalio` in the API would be a new dependency.
3. Candidates streamed by the API from the private bucket (ADR 0040), no public angle URLs?
4. Ticket rules? EUR 4.99 against ~USD 3.8 worst case leaves little after store fees.
5. Caps: USD 4 a spawn, USD 30 a day in their own pool, 1 active + 2 a day per user, 3 concurrent?
6. Redraw once on a failed look check (a second paid retry beyond ADR 0032), or notes only as in ADR 0029?
7. Who pays for a live spawned genial (EUR 6 a day each, plus admin review time)? A cap on live ones?
8. New genials hidden until their intro is approved; archived if it is rejected?
9. Expiry 72 h, files 7 days, form text 30 days?
10. Prices missing: FLUX edit-image (angles), FLUX inference ids, the look check's real cost.
11. A push when the looks are ready? 12. `Idempotency-Key` on `POST`?
