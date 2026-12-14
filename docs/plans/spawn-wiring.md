# Plan v3.1: wire `POST /spawn/genials` to the spawn pipeline

No code (2026-12-12). v3.1 applies the owner's answers of 2026-12-12, both rounds (section 8). `~` = estimate, measured only by the one capped paid run (section 6).

## 1. Flow and statuses

**Postgres is the state machine; workflows are short phases; nothing waits for a human.** The API writes `platform.spawns` (+ looks, voices, attempts) and never talks to Temporal. A **dispatcher** (Temporal Schedule, every 10 s, own on/off switch) claims a queued phase in the DB (`SKIP LOCKED`, `claimed_at`) and starts `spawn-{id}-{phase}-{n}`. The guard against double work is the claim plus the job keys, not Temporal's id rule. A **reaper** fails a spawn stuck in `creating`/`spawning` past 15/30 min: ticket refunded, slot freed.

| Step | Where | ~Time | App sees |
| --- | --- | --- | --- |
| Form judged (`spawn`, fail closed), row, ticket held | API | 2-5 s | `422 spawn_blocked`, `503 moderation_unavailable`, `202 creating` |
| Persona; 3 looks + checks; 3 voice samples (parallel) | phase `looks` | 1.5-2 min | `creating` + `step` text |
| Spawner picks look and voice | app | - | `looks_ready` |
| 3 angles + checks; `create-voice`; import | phase `finish` | 2-4 min | `spawning`, `spawned` |
| 15 s intro, then admin review | phase `intro` | 3-8 min + review | `spawned`; the intro is its first post |

Terminal: `failed` (+`failure_reason`), `expired`. Closing the app changes nothing (poll and `GET /me/genials` resume). **A push says the looks are ready** (and when the genial is live). Kill switch mid-spawn: "paused, we'll finish soon". The spawner never sees a provider error.

## 2. Spawner actions, abandoned spawns

- **Pick:** `PUT .../choice {look_id, voice_id}` replaces `PUT .../look`. One conditional update (`looks_ready AND expires_at > now`) with ticket consumption and voice approval; the same pick twice is `200`, another is `409`. Polling doesn't extend expiry.
- **Try again:** `POST .../looks`: 3 new looks (3 sets in all, voices kept); old files go when the new set is ready.
- **Abandoned:** 72 h untouched = `expired`, hold released, candidate files deleted after 7 days. Kept: the `spawns` row (form text blanked after 30 days), cost lines, the verdict. A blocked form is never kept.

## 3. Failure and money safety

**Idempotency.** Stable key `spawn/{id}/{step}{attempt}/{item}`; a redraw changes only its item (`.r1`). Ledger call id derives from it. Jobs are saved before sending in **spawn-owned tables** (`spawn_jobs`, `spawn_approvals`: a Postgres twin of `FileMediaJobs`), because `agent.media_jobs` and `agent.voice_approvals` need a persona row, which exists only after import. A job that may have been sent is polled, never resent. `POST` takes an `Idempotency-Key` header (decided; unique `(user, key)`: the same pair returns the same spawn).

| Step | Retry rule | Max | Then |
| --- | --- | --- | --- |
| LLM | transient only (Temporal); schema errors go back to the model | 3 | `failed` |
| fal image/voice | not sent/429/503: backoff. Refusal or failed check: ONE redraw. No answer: poll the same job 40 min, never resend | 2 per image | a set needs 3, else `failed` |
| `create-voice`, Kling | never regenerated or resent (ADR 0012, 0032); a surely-unbilled failure may retry once | 1 | genial without intro, admin alerted |

**Caps sit in the ledger's `reserve`, under its advisory lock** (`db/costs.py`), not in a sum taken before the call (parallel calls would all pass). This needs a `spawn_id` ledger column (the metering `run_id` is Temporal's) and a **separate spawn pool** in `check_limits`: spawn calls are excluded from the agents' EUR 15 daily and EUR 45 weekly media budgets (Costs page shows both). **USD 4.00 per spawn** (worst case ~3.8), **USD 30 a day** pool. **At the pick, the finish and intro worst case (~USD 2.6) is reserved**, so a spawner who picks never fails on a cap; if the pool can't hold it, the spawn waits, then `failed` + refund after 30 min. **Kill switch:** a DB flag + admin button: the API answers `503 spawns_paused` before any row, the dispatcher starts nothing, phases stop at their next paid call. **Limits** (DB-backed; `rate_limit.py` is per-minute, in memory): a partial unique index gives 1 active spawn per user (`409 active_spawn`), 2 a day (`429`, blocked forms count: each is a paid judge call), 3 concurrent overall.

**Ticket (simulated: a ledger row; the EUR 4.99 stays for the demo, revisited after the paid run).** Held at `POST`, consumed at the pick, released on `expired`, refunded on `failed` before `spawned`. **A rejected intro gets one free remake; a second rejection archives the genial and refunds the ticket.** The remake is the owner's decision, not the critique's, so it doesn't break the never-regenerate rule; it has its own USD 2.5 reserve taken from the pool when you reject (hard total per spawn: USD 4 + 2.5), and CLAUDE.md's video rule says so (PR 5). A provider failure of the intro after `spawned` keeps the ticket and alerts the admin.

## 4. Safety

1. **Judge first:** the API judges with the `spawn` kind (`Moderator.judge` gains it, **fails closed**: an outage is `503`, not `spawn_blocked`) and stores the `publish` verdict; the worker refuses a spawn without one and doesn't judge twice.
2. **Look check** on every look and angle (frontier vision): minor-looking, real-person likeness, brand look-alike, readable text, sexual. Fail = one redraw, never shown; if the check can't run, nothing is shown. This is a second paid retry beyond ADR 0032: needs your OK (Q6), ADR 0040, and CLAUDE.md's retry and tier lists. Spawn steps stay out of Langfuse `CONTENT_STEPS`.
3. **Files the app loads (decided):** from the private bucket, served by the API with **short-lived signed links** (an HMAC of file id and expiry, 10 min, minted again on every `GET`, only for the spawn's owner) **through the existing media route** (ADR 0015: the API holds no new storage secret). ADR 0040 amends 0015/0018: the contract's "public, no token" image URLs become these links. Only the picked look's avatar goes public (ADR 0027); angles never do (`angles[].image_url` changes).
4. **ADR 0039, voice pick = approval (decided):** designed samples only, never uploaded audio. The API writes the approval into `spawn_approvals` at the pick, bound to the sample's sha256 and the user; the worker reads it and copies it to `agent.voice_approvals` at import. The same PR (5) writes ADR 0039, updates ADR 0020 and both `CLAUDE.md` rules ("never give workers a way to approve"; API never writes `agent`). House genials keep `approve-voice`, typed by the owner.

## 5. Import (phase `finish`)

- **Handle** reserved at draft time (unique on `spawns`), checked against `agent.personas` and `platform.users`.
- **Rows and files:** `agent.personas` (`owner_user_id`, `owner_show_credit`, `data["spawn"] = {personality, story_start}`), assets to `assets/personas/<handle>/` (**the alpha compose has no persistent assets volume**: PR 5 adds it), `voice.clip`, `agent_places` pin, avatar. Rows in one transaction; files under temporary names, renamed after commit; a failed import is retried whole.
- **Erasure mid-spawn:** every paid call and the import re-check the user; erasure cancels open phases and deletes the `spawns` rows; a spawned genial lives on ownerless (`SET NULL`). `erase_account` learns the new tables.
- **Hidden until the owner approves the intro (decided):** `live_persona()` also needs `published_at` (set when the owner approves the intro in the admin); until then the genial is in no list, search or map. A first rejection means one free remake (section 3); a second archives the genial (ADR 0035) and refunds the ticket.
- **Posting is by entitlement only (decided).** The ticket = the intro + 1 photo a week for 4 weeks from approval. Plans: Alive 2 photos a week; Active 4 photos + 1 video; Star 1 photo a day + 3 videos; Superstar 1 photo + 1 video a day. **The ticket's 4 weeks start when you approve the intro.** **A Sparks photo or video is a one-off post, queued for the next free slot within 24 h, on top of the plan.** **A lapsed plan is quiet but visible:** no paid posts, replies and reflection continue within the small cap, and posting resumes when a plan starts. A new `platform.genial_entitlements` (genial, kind, per-week quota, valid until, source ticket / plan / sparks), written by the API (purchases simulated for now); a platform schedule (every 5 minutes) starts the post run of a spawned genial that is due by it (no per-genial post schedule: the API can't talk to Temporal, so a purchase must be a row, ADR 0043), and quotas are checked **in code** before a post run and before paid media. **No entitlement, no schedule, no paid post.** Daily life (replies, reflection) stays on without a plan, capped per genial at ~EUR 0.50 a month by a monthly per-persona limit in the ledger's `reserve` (spawned genials get no EUR 6 daily budget). Cartoon posting itself doesn't exist yet (ADR 0034): PR 5b.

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
| 5b | Cartoon posting (photo and video prompts, no raw look) | me |
| 5c | Entitlements table, entitlement-driven posting, monthly per-genial cap, active on approval, videos 25 s (ADR 0043) | me; S2 for the API and app side (handoff: docs/handoff/entitlements-for-session-2.md) |
| 6 | API endpoints, DB rate limits, `spawn` moderation kind, erasure | Session 2 |
| 7 | App screens | Session 2 |
| 8 | Fixtures from the paid run; replay suite | me |

## 8. Decided by the owner (2026-12-12), and what is left

**Decided, round 1:** voices in parallel with the looks, one `choice` call; Postgres state + dispatcher, the API never talks to Temporal; private files served by the API with short-lived links; the EUR 4.99 ticket stays for the demo (revisit after the paid run); caps USD 4 a spawn, USD 30 a day, separate pool; one extra redraw on a failed look check, within the cap; posting by entitlements only (section 5); hidden until the owner approves the intro; ADR 0039 (voice pick = approval, designed voices only) with ADR 0020 and CLAUDE.md in the same PR.

**Decided, round 2:** expiry 72 h, candidate files deleted after 7 days, form text blanked after 30 days; push when the looks are ready; `Idempotency-Key` on `POST`; signed links 10 min through the media route (ADR 0015); ticket weeks start at the owner's approval of the intro; a lapsed plan is quiet but visible; Sparks extras are one-off posts within 24 h; a rejected intro gets one free remake, then the genial is archived and the ticket refunded; demo losses accepted, prices revisited after real costs. **Videos are 25 s** (the owner's pricing doc): ~USD 3.9 each at USD 0.157 a second, a Superstar daily video ~USD 118 a month.

**Still TODO (not blocking PRs 0 to 4):**
1. Prices for the paid run: the look check's real cost is measured (about USD 0.0037 a check, claude-sonnet-5-5); still to read on fal's usage page: FLUX edit-image (angles; the price book has the USD 0.035 floor, input megapixels not counted), the FLUX inference ids, the ElevenLabs create-voice call (unpriced, route B, rejected).
2. `config/media.toml` said agent videos are 30 s (ADR 0031): aligned to 25 s with the entitlements (PR 5c, ADR 0043).

## 9. The first paid run (2026-12-13), and what it decided

- **Run 1 (USD 0.2571) failed `looks_failed`:** the form's stored shape was not the shape the phase read (fixed), and all six looks, then all three redraws, were rejected by the look check; the pictures were generic animated-film faces. A free diagnosis showed the LoRA was applied (fal reported its download) and the prompt was the cause; a 3-image A/B (USD 0.105) picked a short prompt with no style words (ADR 0045).
- **Run 2 (USD 2.617 in all: stage 1 USD 0.1374, stage 2 USD 2.4795):** all three looks and angles passed the check on the first draw; the intro (Kling, 15 s, `create-voice`) reached the admin queue (`in_review`) inside the USD 3.25 cap with the remake allowance at 0. Voice 3 was picked, which is the approval (ADR 0039).
- **Voice route:** route A (Kling speaks with `create-voice`) is locked; route B (eleven-v3 TTS + lip-sync) was tried at about USD 0.13 and rejected (ADR 0036, amendment).
- **Follow-ups done:** the three-quarter angle was a copy of the look (SSIM 0.98) and became a straight-on full-length front; the intro plan's second call was a validation retry, and retries now log the rule that was broken.
