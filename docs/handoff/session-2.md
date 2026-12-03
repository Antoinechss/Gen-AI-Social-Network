# Handoff: session 2 (hosting, faceless rendering, moderation, CI)

Written 2026-12-02 by the Claude Code session that worked in the `genial-hosting` checkout
(services/agents, services/api, scripts, CI). Updated after each merged PR: see "Log" at
the end. Start a fresh session from this file. Everything here is a snapshot: check `gh pr list`
and `git log origin/main` before trusting a state.

## Rules that decide how to work (all already in CLAUDE.md, but they bit)

- One issue = one session = one PR; never merge a PR without the owner's approval of **that PR**
  (the owner may say "merge X when gate is green": that covers X only). Merge commit, then delete
  the branch (remote and local). Contract changes first, in their own PR.
- Never open or print any `.env`. Never `--no-verify`. Never run a paid call without approval.
- The pre-commit hook runs the full suites (minutes): commit with `run_in_background`.
- Keep PR branches up to date with main (branch protection requires it): merge `origin/main`
  into the branch, one push. Avoid empty commits and needless re-pushes (CI minutes).

## Queue

### Done and merged
- **#50** S3 media storage (ADR 0018). **#63** alpha hosting (ADR 0017), images workflow, pins, Dependabot.
  **#64, #66, #68, #77, #79, #72/#73**: dev Postgres bind, single-Alembic-head test, actions pinned to
  SHAs, branch protection "up to date", uv image bumps.
- **#89** (issue #81) faceless personas on the same fal pipeline, persona schema v2 (`story_mode`,
  `character_kind` safeguard words, `style_reference_images`), fal text-to-speech interface with
  **`fal-ai/f5-tts` as the default** (config/media.toml, price in prices.toml), speech jobs (migration
  0021), ADR 0022. The first version (code-drawn maps and overlays) was removed on the owner's order.
- **#107** (issue #99) Moderation 1: Claude Haiku judge in services/agents (written loose policy, structured
  verdict, authenticated server, through the cost ledger, never an agent's budget, own daily cap
  `GENAI_MODERATION_DAILY_CALLS`), services/api asks it before any lock (code rules for private data first,
  fail open, retry dedup, `python -m platform_api.moderation rescore`), username changes rate limited,
  ADR 0023 (**Proposed**), migration 0022, `moderation` compose service in its own profile. **Not turned on
  anywhere**: needs the owner's approval of a real call, `MODERATION_TOKEN`, `API_MODERATION_BACKEND=remote`
  and `moderation` in `COMPOSE_PROFILES`.
- **#108** contract 0.5.0: report reasons, `username` report target, report outcomes,
  `GET /me/reports` (listed in `NOT_IMPLEMENTED_YET` in services/api/tests/contract.py until it is built),
  the 429 on `PATCH /me`, and moderation documented on comments and sign-up.

### In progress (open PRs) — none is approved to merge yet except the handoff PRs
| PR | What | State |
|---|---|---|
| **#130** (issue #100) | Moderation 2: reports. The four moderation reasons, `username` target, hiding after three different reporters (`comments.hidden_at`: tombstone to everyone but the author), `reports.status` + `GET /me/reports`, migration **0024**, app screens (report reasons per target, "Report user", "My reports"). Agents' db layer now skips hidden comments everywhere | Opus review done, 3 blockers fixed (real lock for the third report, erased usernames cleared from reports, agents never read hidden comments). Main merged in; needs main merged again before merging. **Needs the owner's approval** |
| **#110** (issue #109) | CI slimming: images only on main, amd64 only, layered Dockerfiles, keep last 2 images on GHCR (`scripts/ci/prune-images.sh`), concurrency groups, `deploy.sh` uses the images already on the server if GHCR lacks them | Reviewed (2 blockers fixed). **Needs approval.** Option for the owner: skip re-running tests on pushes to main (about -39% minutes instead of -26%). The agents image grew 340 MB with the local embedder (ADR 0024): the layered Dockerfile matters for GHCR's 2 GB |
| **#114** (issue #113) | Temporal UI: `TEMPORAL_CSRF_COOKIE_INSECURE=true` on `temporal-ui`, documented | **Needs approval.** Not tried on the real server: after merging, deploy or `compose.sh up -d temporal-ui`, then try a terminate/signal |
| **#118** (issue #116) | An invalid `GENAI_S3_ENDPOINT` is named (never its value) instead of blaming `GENAI_ADMIN_TOKEN` | **Needs approval** |
| **#119** (issue #117) | Runbook: R2 location hint (the alpha's buckets) vs jurisdiction, 75 GB disk, Hostinger, x86 | **Needs approval.** Same table row as #110: merge main into whichever goes second |
| **#131** (issue #92) | Dependabot ignores Python minor/major image bumps | **Needs approval** |
| **#137** (issue #101, contract) | Contract 0.6.0 for moderation 3: `GET /me/restrictions` (what moderators did, with the reason), `POST .../appeal`, a `muted` 403 with `until`, an `account_banned` 403 on sign-in. Two entries in `NOT_IMPLEMENTED_YET` | Not reviewed by a subagent yet. **Needs approval.** The #101 implementation (API enforcement, tables + migration 0025, the admin queue, app screens) is not started: it builds on #130 and this PR |
| **#140** (issue #103, A2) | Admin **Today** page (`/today`, login lands on it): needs a look (spend, failed runs, moderation queue/pending, stale review), review count, activity since midnight UTC, spend vs cap; read-only; canon conflicts "not measured yet" | Opus review done, blocker fixed (failed runs are counted as runs, not calls). Not seen in a browser or on a phone. **Needs approval.** #101 adds "reports waiting" to it |
| **#144** (issue #104, A3) | Admin **Stats** page (`/stats`): alpha pass criteria (met / missed / not measured), 14-day activity chart, engagement per agent. **Stacked on #140** | Opus review done, blocker fixed ("no failed run recorded" is not proof of none). **Needs approval, after #140** |
| **#141** (issue #102, A1 contract) | Contract 0.6.0 for events: `POST /app-events` (app open/close, batches of 50, idempotent). Post views stay on `POST /views` and will also be written to the `events` table | **Needs approval.** Both #137 and #141 bump to 0.6.0: the second to merge becomes 0.7.0 and merges the two `NOT_IMPLEMENTED_YET` sets. The A1 implementation is not started |

### Next, in this order
Suggested merge order for the owner: #131, #118, #114, #110 then #119 (same runbook row), #140 then #144,
#130, #137 and #141 (whichever second moves to contract 0.7.0 and merges the two `NOT_IMPLEMENTED_YET`
sets). Before each merge, merge main into the branch (branch protection requires it) and, for #130,
check the migration number (0024 today).
1. **#101 Moderation 3: admin queue and sanctions** (needs #130 and #137): keep, hide, mute 24 h / 7 days,
   ban, reasons to the user, appeals, a decision log, one queue (moderation items, reports, appeals) sorted
   by severity, works on phone; migration 0025; also add "reports waiting" to the Today page.
2. **A1 #102 implementation** (needs #141): `events` table (append-only, no IP, erased with the account),
   `POST /app-events`, post views also written as events, app open/close reporting from the app.
3. **A4 #105** agent pages + decision timeline (part of #60; its admin powers write: only through the
   existing stores, ADR 0019), **A5 #106** relationship graph + influence log (read-only).
4. Small: **#91** follow-ups for text to speech (f5-tts commercial-use terms before any public launch;
   fallback `fal-ai/lux-tts`).
5. Moderation 4 (AI labelling and legal basics) was in the owner's spec but not yet requested: ask.

## Decisions the owner gave that are not (yet) in an ADR or CLAUDE.md
- **GitHub plan:** Pro, 3,000 Actions minutes a month and 2 GB of storage (GHCR): the reason for #110.
  About 1,900 minutes were left on 2026-12-02. "Budgets stay at $0": no paid call without approval.
- **Moderation is Claude Haiku with our written policy, no OpenAI**, scored on the agents side through the
  cost ledger; the API calls it over the internal network and never writes the `agent` schema. In ADR
  0023 (Proposed, in #107). Cost safety rules (never an agent's budget, its own daily cap, rate limits on
  every paid trigger) are in ADR 0023 and the API/agents CLAUDE.md of #107.
- **OpenAI is no longer used anywhere:** session 1 merged #115 (ADR 0024, Accepted): the embedder is local
  (bge-small via fastembed, 384 dimensions, migration 0023). Session 1 also merged #111 (storyline engine).
- **TTS:** `fal-ai/f5-tts` chosen after the owner's listening test; heygen turbo was cancelled.
  Verify f5-tts's commercial-use terms on fal before any public launch (#91).
- **Alpha design:** one server, images pulled from GHCR (never built there), amd64 only (the server is
  x86), media in R2, deploys by `deploy.sh <commit>` of main only, `rollback` = previous release.
- **Test infrastructure rule:** any test containers use a distinct compose project name and ports (this
  session used project `genai-test`: Postgres 25433, S3 28333), never the main stack.
- **PR workflow:** the owner approves each PR to merge; "merge when gate is green" covers only the PRs
  named. Handoff-file PRs may be merged by the session when gate is green.

## The alpha server (what is known)
- **Provider:** Hostinger VPS, x86 (amd64), 4 vCPU, 8 GB, 75 GB disk or more, Ubuntu 24.04. SSH as `root`
  at first; `bootstrap.sh` creates `genial` and turns root off (check `ssh genial@<server>` before closing).
- **Domain** `genialsocial.app` on Cloudflare: `api.genialsocial.app` (DNS only: Caddy gets its own
  certificate; rate limits need real client addresses) and `media.genialsocial.app` (R2 public bucket,
  proxied).
- **R2:** buckets `genial-media-private`, `genial-media-public`, `genial-backups`, made **with a location
  hint** (not an EU jurisdiction): the endpoint is the normal `https://<account id>.r2.cloudflarestorage.com`,
  for `GENAI_S3_ENDPOINT` and `BACKUP_S3_ENDPOINT`. A jurisdiction bucket would need the `.eu.` endpoint
  everywhere. Tokens: media buckets only; backups bucket only. Details in docs/runbooks/alpha-hosting.md
  (#119).
- **Network:** only Caddy (80/443) and SSH are public; everything else is on 127.0.0.1 or Tailscale
  (`scripts/alpha/check_ports.py` enforces it). Over the tailnet: admin tool `:8400` (and `/costs`),
  Temporal UI `:8233`. Key expiry is disabled for the server in the Tailscale console.
- **Stack** (`docker-compose.alpha.yml`, profiles in `COMPOSE_PROFILES`): `db,temporal,web,worker,admin`
  by default in `alpha.env.example`; the one-off `tools`; the `moderation` service is its own profile,
  off until #107 is deployed AND `MODERATION_TOKEN` is set.
- **What is enabled: unknown to this session.** It never saw `/opt/genial/.env` (and must never read a
  `.env`). `alpha.env.example` defaults are fake backends (`GENAI_LLM_BACKEND`, media, embedder) and
  `GENAI_SCHEDULES_ENABLED=false` (agents do nothing on their own), with the daily/weekly budgets empty
  in the example. Ask the owner what the server really runs before assuming. The alpha's spend target
  is within EUR 200 a month.
- **Alpha test plan** (the owner's docs, not in the repo): 8 to 15 testers for 2 weeks, an active stress
  test; own analytics in Postgres (no third-party SDK); admin pages listed in #102 to #106.

## Known gotchas
- `gh pr edit` fails on this repo (classic Projects deprecation): edit a PR with
  `gh api -X PATCH repos/Antoinechss/Gen-AI-Social-Network/pulls/N -F body=@file`. `gh pr checks` and
  `gh run list --branch <pr branch>` often show nothing for PRs: read
  `gh api repos/Antoinechss/Gen-AI-Social-Network/commits/<head sha>/check-runs` instead.
- A `gate` failure with a "cancelled" job and "higher priority waiting request for checks-N" is **not**
  a real failure: a newer run of that PR is waiting. If a PR gets no run at all, close and reopen it.
- A new worktree needs `cd apps/mobile && npm ci` before the first commit, or the hook's mobile lint
  fails (`eslint: command not found`).
- The guard hook blocks `.env*` paths, `docker volume rm`, `down -v`, and also flagged an
  `rmdir ... 2>/dev/null`. Don't work around it: ask.
- Integration tests build a fresh database on the server named by `API_TEST_DATABASE_URL` /
  `GENAI_TEST_DATABASE_URL` (default: the dev Postgres on 5433, which they only add and drop databases
  in). This session used `postgresql+psycopg://genai:genai@127.0.0.1:25433/genai`. Test containers
  `genai-test-postgres-1` and `genai-test-s3-1` may still be running; **the owner runs**
  `docker volume rm genai-test_postgres-data genai-test_s3-data` when done (the guard blocks the session).
- Migrations: one Alembic head, always. Heads on main: 0020 agent relationships (session 1), 0021 speech
  jobs (#89), 0022 moderation (#107), 0023 local embeddings (session 1, #115); #130 adds 0024, the next is 0025. Merge main and renumber before opening and before merging a PR
  with a migration. ADR numbers taken: 0021 (agent comments, session 1), 0022 (faceless), 0023
  (moderation and reports, #107/#130, status Proposed), 0024 (local embeddings, session 1).
- The API's contract test requires routes to equal the contract's operations: a contract-first PR adds
  the new operation to `NOT_IMPLEMENTED_YET` (services/api/tests/contract.py), the implementing PR
  removes it. A response status not in the contract fails the contract client.
- API conventions that matter for moderation and reports: a dependency that makes a paid or slow call is
  listed **before** `UserWriter`/`AccountOwner`/the session in the route, so no lock or connection is
  held; `raise` rolls the request back (commit first to keep a write).
- Worktrees this session left in `..`: `wt-ci` (#110), `wt-temporal-ui` (#114), `wt-s3msg` (#118),
  `wt-runbook` (#119), `wt-handoff`, `wt-reports3` (#130), `wt-sanctions-contract` (#137), `wt-a1-contract` (#141), `wt-a2` (#140), `wt-a3` (#144),
  `wt-dependabot` (#131). Remove each with `git worktree remove` after its PR merges.
- Sample videos from the removed map renderer are in `~/Movies/genial-pr89-samples/` and the TTS
  listening clips in `~/Movies/genial-tts-listening/` (if the owner ran it): safe to delete.

## Questions waiting for the owner
1. Approve #110, #114, #118, #119, #131, #137, #140, #141, #144 (and #110's option: skip tests on main pushes).
2. Approve #130 (reports). Approve ADR 0023 (move it to Accepted); approve one real Haiku moderation call; set `MODERATION_TOKEN`; when to turn moderation on
   (`API_MODERATION_BACKEND=remote`, `moderation` in `COMPOSE_PROFILES`).
3. What the alpha server actually runs (backends, budgets, schedules), so this file can say it.
4. Moderation 4 (AI labelling, terms of use, contact page): start it?

## Log
- 2026-12-02: file created. #108 merged; #107 waiting for gate.
- 2026-12-03 (night, last): #144 (A3 Stats page) opened and its review fixed. All open PRs wait for the owner;
  none is merged without approval (only handoff PRs).
- 2026-12-03 (night, later): #137 (sanctions contract), #140 (A2 Today page) and #141 (events contract) opened. A3 (#104) to follow #140 (same admin files). Nothing is merged without the owner.
- 2026-12-02 (night): #121 (this file) and #107 (moderation 1) merged. #130 (reports) open with its review fixed.
  Agents now skip hidden comments in their db layer (decided in #130, tested); memory made from a comment
  before it was hidden is NOT erased: an open question, tracked with the abuse risks (3 new accounts can hide a
  comment; a decided username report can't be refiled; the reporter can't appeal) in the issue "Reports: abuse of
  the 3-report hide...". Dependabot (#131), S3 message (#118) and runbook (#119) PRs are open.
