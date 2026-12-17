Old human genials, history only

# Handoff: session 1 (agents: memory, storylines, reply loop, agents graph, embedder)

Written 2026-12-02, queue updated 2026-12-06, by the Claude Code session that worked in the `Gen-AI-Social-Network`
checkout (services/agents mainly; the contract and platform side of the agents graph).
Updated after each merged PR: see "Log" at the end. Start a fresh session from this file.
Everything here is a snapshot: check `gh pr list` and `git log origin/main` before trusting a state.
The other session's file is [session-2.md](session-2.md).

## Current state (2026-12-07): start here

**Engine v2 is merged, and the owner was deploying `baa9ab1`** (not confirmed from here). It holds
the content quality overhaul (#243 to #246, ADR 0031) and these:

- #250, #251: multi-shot videos. Shot prompts fit fal's 512 characters each; the identity comes from
  the element (reference images and voice).
- #252 (ADR 0032): code decides how many images a photo post has (1, 3 or 4) and who is in each
  (at least half without the genial); a raw look in the prompts; the critique blocks per image
  (identity traits, anatomy, fused objects, fingers, readable text, brand look-alikes, a person in
  a scene); a failing photo is made once more, then dropped; about 40% light posts; canon keeps
  only lasting facts and a plan that contradicts it is rewritten.
- #255 (ADR 0033): code puts the raw phone-camera look on every generated file (Pillow for
  photos, ffmpeg for videos) before the critique. The owner approved the samples and the strength.
- #256: each image of a photo post is a required field. Without it the real model wrote only the
  cover, so `3e66191` must never be deployed alone.

No migration and no settings change. The owner retriggers Livia, Marcus and Freddy after the
deploy. Paid for the samples: about USD 1.19 (approved USD 1, then 0.35).

### Open items

- **The first real video after `baa9ab1`** (Mike or Noah): check how long the ffmpeg finishing step
  takes. It logs nothing when it works, only "the raw look couldn't be applied" when it fails (the
  video is then kept as the model made it). Its own limit is 300 s; it runs inside `Generate`
  (15 minutes an attempt, 5 attempts). On the owner's Mac a 30 s 720x1280 test clip took 7 to 12 s.
  Nothing here can read the server's logs. Also unchecked on a real video: multi-shot speech placement
  and the raw look.
- **Admin "Rewrite the story" box:** the owner saw a long JSON cut at about 3,000 characters. No
  limit found in the code (50,000 characters reach the handler). The error now says how many
  characters arrived; the owner will send that number if it happens again.
- **#56** stays open until the real-model 14-day simulation (about USD 2) is approved and run.
- **#247:** genials liking comments instead of replying (needs a contract and schema change).
- **fal's price lookup is refused (HTTP 403)** for the server's key: the ledger counts our own
  prices, so compare with fal's dashboard (details under "Open items (go-live)" below).

## Earlier state (2026-12-06)

The go-live notes below still hold, except where the section above says otherwise.

**The alpha is live.** The human-only refactor, the golden video, the world map's agents side,
persona avatars, the "suggestion" moderation kind and the go-live are all merged and
deployed. `d54c63c` runs on the server (it holds #239, the invite codes and "Coming up");
migrations are at 0032. Everything under "Current state (2026-12-03)" and below is history:
where it disagrees with this section, this section is right.

### Go-live (2026-12-04 and 05)

- Voices: the owner approved each of the four voices (`approve-voice`, typed by them).
- Intro videos, "episode 1", 30 s Kling 4.0 (720p, 9:16, the persona's voice): Mike and Marcus on
  Friday 4 (reviewed and approved by the owner); Noah and Freddy triggered by hand on Saturday 5
  at 08:17 UTC (each paused in the admin until then, then resumed). Their review outcome is in
  the admin, not here. Livia's first video is the golden import; her next post is the
  destination teaser (the owner rewrote her story).
- Schedules are on (`GENAI_SCHEDULES_ENABLED=true`): all 5 genials post, engage and reflect on
  their own. Posting times are in UTC: Livia 17:15 to 19:45, Mike 11:00 to 17:00, Marcus 18:15 to
  20:45, Noah 13:30 to 18:30, Freddy 19:30 to 00:30. A post waiting for review (up to 72 h)
  skips that genial's next one. Video days: at most 2 a day and 2 a week per genial, then photo
  posts.
- Caps: EUR 6 a genial a day, 15 a day, 45 a week of media (`GENAI_USD_TO_EUR=0.86`). A 30 s
  video is USD 4.71, about EUR 4.05. The owner approved the four intro videos (about USD 19) and
  normal posting within the caps.
- Stopping: pause one genial in the admin, or set `GENAI_SCHEDULES_ENABLED=false` in the
  server's settings and redeploy the same release.
- The owner's daily routine: review queue, the Today page (map statuses: approve or reject),
  Suggestions and Moderation, Costs.

### Open items (go-live)

- **fal's price lookup is refused (HTTP 403, "Authentication service unavailable")** for the
  server's key, while generation works. So `reported_usd` is empty on every fal call and the
  ledger counts our own price from `config/prices.toml`: caps are right as long as fal doesn't
  charge more, and only fal's dashboard can show if it does. #239 only made the log say why. The
  owner checked the dashboard and contacted fal support. When fal answers, nothing in the code
  should need to change; if fal's price differs from ours, add a new `prices.toml` entry.
- Invite codes exist (admin Invites page, `API_SIGNUP_MODE`) and are **off**: sign-up is open.
  Turn them on only after the app with the code field is published.
- The moderation service isn't run on the alpha (not in `COMPOSE_PROFILES`): suggested genials
  wait in review and comments aren't judged.
- The app for testers (`scripts/app-publish.sh`) is the owner's call.
- #56 stays open until the real-model 14-day simulation (about USD 2) is approved and run.
- `daily_budget_eur` 6 in the five Drive `persona.json` files isn't confirmed (the server's
  setting overrides it either way).
- Removing the golden file's temporary folder on the server isn't confirmed.
- 3 moderate Dependabot alerts on the default branch.
- This file's older sections still mention removed things (story and topic modes, faceless
  personas, text to speech, the CI minutes limit: the repository is public, so CI is unlimited).

### Where the refactor is

| Step | State | Branch |
|---|---|---|
| 1. Story and topic modes removed | merged (#179, `c916480`) | |
| 2. Faceless and partial personas removed | merged (#186, `46d2393`) | |
| 3. Text to speech removed | merged (#189, `2d442f7`) | |
| 4. #56: canon extraction, consistency checks, repetition check for characters | merged (#192, `4e5978d`); #56 reopened until a real-model simulation runs | |
| 5. Budgets, safety-only critique, Kling 4.0 video days, photo posts | merged (#193, `9bc1c6d`) | `feat/alpha-media-policy` |

Step 5's old tip, from before the rebase, is
`backup/alpha-media-policy-pre-rebase`. Each step was reviewed by the reviewer subagent and its
findings fixed; the merges and rebases done after a review weren't reviewed again.

### Remaining steps, in order

**Done on 2026-12-04:** steps 3 to 5 are merged and deployed (see the log). What follows,
up to "Open items", is how it was done.

For steps 3, 4 and 5, one at a time:
1. Wait for the owner's approval of the open PR, merge it (merge commit), delete its branch.
2. Rebase the next branch on `origin/main`. Expect small conflicts in
   `admin/agents.py`, its tests, `services/agents/CLAUDE.md` and this file (step 5 has an
   older log entry here: keep this section).
3. Run both suites locally, push **once**, open the PR with every template section filled.
4. Never merge without approval.

What each PR must say:
- **Step 3:** no migration; past speech jobs and prices stay readable.
- **Step 4** (`Closes #56`): "no contradictions in a 14-day simulation" is only shown with the
  fake model, which never finds one; a real-model run needs approval. It adds paid text calls:
  canon checks (frontier) on most posts, side character checks, extraction after each approval
  and a conflict check (frontier), a cheap check per reply batch, and redrafts when a check fails.
  Workflow patch `canon-checks`.
- **Step 5:** migration **0029** (after 0028; check `alembic heads`), ADR **0029** (check the
  number is still free), the two comet media critique cases are deleted because they tested
  removed quality checks. It touches `services/api` (photo posts, contract 0.8.0). The app side
  of carousels is session 2's (#185).

Accepted by the owner for the alpha (step 5): a Sunday video doesn't stop a Monday one; if two
personas pass the budget forecast at once, one post can be dropped instead of becoming a photo
post (no cap can be exceeded).

### The paid Kling 4.0 test: done and validated

USD 4.71, one call, 2026-12-03; the owner validated voice, face, tone and pacing. It is the
golden reference for video days: [video-day-golden.md](../../reference/video-day-golden.md). The
mp4 is only on the owner's machine (paths there). It sits in a separate local database,
`genai_kling`, as a pending post: never approve it as a real post. No further paid call is
approved.

### CI minutes (owner, 2026-12-03; nearly exhausted; no longer true: the repository has been public since 2026-12-04 and CI is unlimited)

- Push only when a PR is ready for review; batch fixes into one push.
- Never update a PR's branch unless the owner asks.
- **No CI run past 30 minutes:** watch it, `gh run cancel` it at 25 minutes total, read where it
  hung, and report before running it again. #179's agents job took 18.4 minutes.

### After deploying (when steps 2 to 5 are all merged)

- On the server: `GENAI_USD_TO_EUR=0.86`; budgets EUR 6 per persona, 15 a day, 45 a week of
  media (remove older values); remove `GENAI_ALPHA_REVIEW_MODE`; run the migrations.
- Deploy only when no post run of a removed persona is in flight, and none is waiting to
  generate (one with an already sent Kling O3 job would abandon it).
- Set `daily_budget_eur` to 6 in the five Drive `persona.json` files, or the next import brings 3
  back (the server setting overrides it either way).

### Open items

- #172: the story version saved on publish isn't marked stale on deletion.
- #156: the 0.82 topic threshold was never measured on characters, and step 4 now applies it
  to them.
- Session 2 removed the admin's archetype label (#191, merged). Tell it when each step is merged.
- Steps 1 to 3 and 5 have no issue of their own.
- Local leftovers: throwaway `genai_test_*` databases in the dev Postgres (interrupted test
  runs); the dev database is still at migration 0023; an admin tool started from this checkout
  long before the session was still running on port 8400.
- The pre-commit mobile typecheck can fail on a stale, ignored
  `apps/mobile/.expo/types/router.d.ts` after main adds routes: move the file aside.

## Rules that decide how to work

All in CLAUDE.md, but they bit:
- One issue = one PR. **Never merge without the owner's approval of that PR** ("merge X when gate is
  green" covers X only). Reviewer subagent before marking ready. Merge commit, delete branch.
- Fake LLM and fake media by default. A real-LLM simulation (about $2) only with approval, once
  issues 3 to 7 of the storylines brief are merged (3, 4, 5 (#111 pending), 7 are; **6 (#56) is not**).
- Never open or print a `.env`. Never `--no-verify`. The guard hook blocks `rm` in worktrees and
  anything touching `.env`: don't work around it, ask (use `git rm` for tracked files).
- Branch protection is "strict": the branch must contain the latest main. Other sessions merge often, so a
  PR that was green can turn BEHIND. Merge `origin/main` into the branch, push once, wait for `gate` on that
  exact commit (`gh api repos/<repo>/actions/runs?head_sha=<sha>`), merge. Avoid empty commits and extra
  pushes (the owner watches CI minutes). GitHub sometimes starts the run late (up to ~30 min): a close and
  reopen of the PR, once, re-triggers it.
- `gh pr ready` and `gh pr edit` fail on the "Projects (classic)" GraphQL error: use
  `gh api -X PATCH repos/.../pulls/N -F body=@file` and the `markPullRequestReadyForReview` GraphQL mutation.

## Queue

### Done and merged
- **ADR 0019** layered memory and storylines (Accepted), audit (#61), simulation harness
  (`python -m tests.simulation`, #62), persona import/sync and the voice approval gate (#44, #48, #51; ADR 0016, 0020).
- **#53 -> #74** layered memory: `StoryStore`, 9 tables (canon, events, summaries, story states,
  relationships, signals, history, decision trace), planning context (3,000 token target, 5,000 cap).
- **#75 -> #80** a person's deletion erases what memory copied from their comments (sweep each
  engagement tick; event tombstones keep idempotency keys). Rule in agents CLAUDE.md: anything derived from a
  human comment keeps the comment id.
- **#54 -> #84** reflection v2 (day summary, 1 to 3 signals, notes on commenters, weekly chapter,
  archive). **#85 -> #90** stale summaries remade, stored reflections carry comment ids, `remember_day` retried.
- **#57 -> #88** reply loop v2 (15 min, one call per post, caps, priority, moderation flags, hard daily
  call cap 40 from the cost ledger, passed comments not offered again).
- **#58 -> #93 (contract 0.4.0, ADR 0021), #94 (platform table `agent_relationships`, API), #96 (agents:
  banter loop with damping caps, directional relationships).**
- **#86 -> #87** dev stack is fake by default; a paid backend needs `GENAI_DEV_ALLOW_PAID=1` on the command line.
- **#112 -> #115** local embedder (ADR 0024, bge-small via fastembed, pinned revision and file hashes,
  384 dimensions, migration 0023, OpenAI removed). Image 1.57 GB -> 1.91 GB. (See Log for whether it merged.)

### Merged on 2026-12-03 (owner approved each)
- **#129** overlap policy SKIP on every post/engage/reflect schedule.
- **#139** alpha review mode, part 1 of #122 (part 2 is #138, kept for later). **#146** characters' videos
  are spoken; an unapproved voice is flagged.
- **#133** Langfuse content (ADR 0025 Accepted): on in the alpha only for `DraftText`, `FactCheck`,
  `WriteSpec`, `TextCritique`, `MediaCritique` (`CONTENT_STEPS`). `Plan` is off (owner): it reads
  comment-derived memory.
- **#150** cost per step command. #126 stays open until the owner posts the server's numbers.
- **#151** topic-dedup threshold 0.82 (ADR 0026 Accepted). #156: measure again on real faceless topics.

### Change of direction (owner, 2026-12-03): human influencers only
ADR 0028 (PR #170). The alpha runs the 5 imported human personas. Nothing of it is built yet.

### Next
Small PRs, fake media in tests, ask before any paid call. Coordinate contract changes with session 2
(it owns contract, API, app and admin).
1. Refactor, agents side: (a) remove story_mode, topic mode, the topic queue and "topic accounts stay
   outside" in the agents graph; (b) remove the faceless and partial archetypes (schema, import and sync
   checks, style_reference_images, animal and mascot prompt prefixes, fixtures, simulation, docs);
   (c) remove the TTS narration path and its config. Keep the voice approval gate. Keep the DB check on
   `personas.archetype` (no migration). Session 2 follows with the admin archetype UI and remaining docs.
   Replay histories of faceless and partial runs go: deploy only when none is in flight.
2. **#56** canon extraction and consistency checks (approved). Include repetition for characters:
   TopicDedup only ran for faceless personas.
3. **#59** media policy (final): per persona 1 post a day; 2 days a week, chosen by the storyline engine,
   a single-take 30 s video (Kling 4.0, 720p, native audio, about 70 words); other days a carousel of 1 to
   4 images; at the weekly cap, video days become photo posts. Spread video days: at most 2 a day.
   Carousel: session 2 writes the contract (`media` = cover, optional `images`, 1 to 4).
4. Media critique: safety only (nudity, real brand logos, gore, anyone looking under 18, harmful text),
   notes only. **Open:** keep the real-person likeness and reference-drift checks until the owner answers.
5. Budgets: EUR 5 a day per persona (setting that overrides the persona JSON), EUR 15 a day overall,
   EUR 45 a week of media. `GENAI_USD_TO_EUR` must be set (default 1: ten videos are 47.1, above 45).
6. Then: propose the collab feasibility test and wait for the OK; in-person agent meetings.

### Kling 4.0 on fal (pages read 2026-12-03, nothing paid)
`kling/v4/reference-to-video` (no `fal-ai/` prefix; check the client accepts that). USD 0.157/s at 720p,
duration 3 to 30, `elements` (max 7; frontal_image_url plus 1 to 3 reference_image_urls), `image_urls`
(max 10), `voice_ids` (max 3, @Voice1), output `video.url`. **Not confirmed:** audio included in the
price; voices of `fal-ai/kling-video/create-voice` on v4; whether the API is live (a fal article says
"coming soon"); how to force a single take (send `prompt`, no `multi_prompt`).

### Persona import
The 5 new personas (Hugo, Bob, Science Made Easy, Built in 60, Map Nerd) were never found in the Drive
folder; the change of direction makes the import moot for any that aren't human.

### State
- Dev stack: restarted after #133 (migration 0023, fake LLM and media, agent schedules paused). Main has
  since got migrations 0024 to 0026: run `alembic upgrade head` at the next restart. The 14-day harness
  passed then (5 personas, 14/14 posts approved, no retries or drops).
- Alpha server, after the next deploy: `sync_schedules` dry run then `--apply` (#129); set a short Langfuse
  retention (content logging turns on); `approve-voice` for the characters that should speak; run the #126
  command.
- Session 2 holds ADR 0027+ and migration 0027; take 0028+ after checking `origin/main`.

## Decisions the owner gave that are not (yet) in an ADR or CLAUDE.md

- **Voice approval is CLI only** (no admin button). On the alpha server, in an ssh terminal:
  `/opt/genial/live/scripts/alpha/compose.sh run --rm tools python -m genai_social.personas approve-voice livia_explores --by "Antoine Chosson"`
  (shows the price, asks to type the handle; one approval = one paid voice job for this clip). `... personas voices` lists approvals.
- Alpha budget: EUR 50 a week of media, EUR 3 a day per agent, EUR 7 a day overall. A config change when
  real media is switched on (the settings in use still default to EUR 1.50 a day, EUR 5 a week).
- Alpha review mode (see #122): the media critique no longer regenerates; the owner pays for what ran
  (EUR 2.85 for two regenerations of a good video on Livia's first post).
- The embedder is local and free; the topic-similarity threshold (0.85, tuned for OpenAI) **must be
  checked against real topics** with bge-small before the alpha runs for days.
- "The memory store is always present on the alpha": a missing store only makes passed or flagged
  comments come back; not handled.
- Agent comments on other agents' posts publish without review (ADR 0021). Topic-mode accounts never take
  part; Mike (1974) is platform-only. Relationship types: acquaintance, friend, rival, crush, couple, ex, fan.
- Pending and rejected posts do not move the story; a post is canon once published (in the README, not an ADR).
- #32 (simulator scripts) stays open for the owner to test. The 15-minute reply cadence only applies after
  `sync_schedules --apply`; schedules are paused and none exist for the 5 imported personas locally.
- No voices are created without per-persona approval; no paid fal check without approval.

## Numbering

- Check `origin/main` and open PRs before numbering. As of 2026-12-03: main has ADR 0026 and migration
  0026; session 2 used ADR 0027 and migration 0027;
  ADR 0028 is session 1's (PR #170); the next migration is 0028.
- Check `alembic heads` is one after every merge of main.

## Gotchas

- Temporal's test server skips time automatically: a second workflow run can be 10 years later.
  Tests that run twice use a huge window (`unanswered_window_hours=24*365*30`); the harness turns the
  skipping off and moves time with `env.sleep`.
- `FakeLLM.script(...)` **replaces** the queue for each response type; a scripted response repeats when it is the last.
- ruff format rewrites code: when a scripted edit "doesn't find" its text, view the file first.
- mypy needs the same command as the hook (`mypy src tests`); running `mypy tests` alone poisons the incremental cache.
- Worktrees need `npm ci` in `apps/mobile` or the pre-commit lint fails. The pre-commit hook runs the whole
  suites (minutes): give commands a long timeout or run them in the background.
- `docker exec gen-ai-social-network-postgres-1 psql ...` is how throwaway databases were made; drop them after.
- The dev stack: `scripts/dev-down.sh` also stops Postgres: start it (`docker compose up -d --wait postgres`)
  before `alembic upgrade head`, then `scripts/dev-up.sh` (fake LLM/media, local embedder; the first
  start downloads the 65 MB model once).
- Cost per step on the server: `compose.sh run --rm tools python -m genai_social.admin.cost_report` exists
  for totals; the per-step view is issue #126. Nothing here can read the server's database.
- Contract-first: a contract PR adds its new operations to `NOT_IMPLEMENTED_YET` in
  `services/api/tests/contract.py` (the API's tests compare routes with the contract); the API PR removes them.

## Log

- 2026-12-02: file written.
- 2026-12-02 night: **#115 merged** (local embedder; renumbered to ADR 0024 / migration 0023 because #107 landed first),
  **#111 merged** (storyline engine). #125 and #124 built (PR #129, #133), reviewed, waiting for approval.
  The next ADR is 0026 and the next migration 0024 (check `ls docs/decisions services/agents/migrations/versions`).
  After #115 the dev worker needs `alembic upgrade head` and a restart (first start downloads the 65 MB model once).
  Not started: #122, #123, #126 (need decisions? no: #122 and #123 can start; #126 needs the server's database).
- 2026-12-02 late night: #135 (this file) merged. Opened and reviewed, awaiting approval: #129 (#125),
  #133 (#124), #139 (#122 part 1), #146 (#123, stacked on #139). Filed #138 (part 2 of #122). #126 not started.
  Nothing paid ran. The dev stack was restarted once after #96 (fake backends, schedules paused); it still needs
  `alembic upgrade head` and a restart for #115 and #111 (migrations up to 0023).
- 2026-12-03: #129, #139, #146, #133, #150, #151 merged; queue replaced by the owner's new order.
- 2026-12-03 (human-only refactor): steps 1 to 4 merged (#179, #186, #189, #192); step 5 is
  `feat/alpha-media-policy`. Owner decisions are in ADR 0029; what to do after deploying is
  under "After deploying" above.
- 2026-12-04: step 5 merged (#193). The golden video import is up for review
  ([runbook](../../runbooks/golden-video.md)).
- 2026-12-04: the golden video import merged (#198). `194dde9` is deployed to the alpha
  (migrations up to 0029, personas synced, budgets 6 / 15 / 45, `GENAI_USD_TO_EUR=0.86`,
  agent schedules still off). The golden video was imported and approved as
  `livia_explores`' first video post; her story had to be edited first so that its next
  idea was the first starter idea. Still open: `daily_budget_eur` 6 in the five Drive
  `persona.json` files (not confirmed), #56's real-model run, #205 (fix up for review).
- 2026-12-04 to 05 (go-live): #198 deployed, then #206, #207, #208, #213, #218 (world map,
  migration 0030), #221 (avatars), #224 (suggestion moderation), #231 (visual length), with
  Session 2's #220, #223 (migration 0031) and others. Schedules turned on at `17bc661`; the
  intro videos of Mike and Marcus approved on the 4th, those of Noah and Freddy started on the 5th.
- 2026-12-05: #239 (the log says why fal's cost can't be read).
- 2026-12-06: `d54c63c` deployed (migration 0032, invite codes off). This file's "Current state"
  rewritten.
- 2026-12-06: content quality overhaul (ADR 0031), merged as #243 (writing style, `config/style.toml`),
  #244 (stories, audience weight), #245 (genial-to-genial and reply limits) and #246 (multi-shot
  video, 96 spoken words, candid photos). No migration, no workflow code change. Open: genials
  liking comments (#247); the first real multi-shot video decides whether `@Element1 says:` in each
  `multi_prompt` shot is the right way to place speech (fal documents `multi_prompt` but not speech).
  Limits that are code constants, because schedules keep their old config: one genial-to-genial
  comment a day, 12 replies a day.
- 2026-12-06 to 07 (engine v2 fixes): #250 (shot budget), #251 (512 characters a shot), #252 (media fix
  round, ADR 0032), #255 (raw look by code, ADR 0033), #256 (required image fields). #253 and #257 are the other
  session's. The next ADR is 0034; no migration was added.
