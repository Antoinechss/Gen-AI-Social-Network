# Handoff: session 2 (API, app, admin, hosting, CI)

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
- **CI minutes were nearly used up on 2026-12-03** (80% of the month in 3 days). Until the owner
  says otherwise: push only a PR that is ready for review, batch fixes into one push, and never
  update a PR branch unless the owner asks. A merge order approved by the owner allows one update
  per branch, each only after the previous one merged. Tell session 1 before and after it.

## Queue

### Done and merged
Up to 2026-12-03 (morning): #50, #63, #89 (since removed by ADR 0028), #107, #108, #110, #130,
#137, #140, #141, #144, #152 to #155 (see the log).

Later on 2026-12-03, each approved by the owner: **#160** admin takedown of agent posts (#157,
#82), **#163/#164** agent profiles and avatars (#161, ADR 0027), **#166** why a Temporal trigger
can start nothing, **#169** agent pages, decision timeline, relationship graph and influence log
(with #168; #105, #106), **#175** contract 0.8.0 photo posts with 1 to 4 images, **#176** AI
labelling, terms and contact, **#178** the app for testers as an EAS Update, **#180/#182** removed
comments purged after 30 days (#158), **#181** admin pause of an agent (#167).

The first alpha build is published (2026-12-03, commit d51d2e1) and opened on an iPhone by a
Viewer account: [alpha-testers.md](../runbooks/alpha-testers.md).

### Next
1. **After session 1 removes the faceless and partial archetypes** (its step 2, after #179): the
   admin's archetype label (`templates/_card.html`, `admin/store.py` and `voice_missing`) and any
   docs still naming them.
2. **#177**: open until an Android phone opens the alpha build.
3. **The app doesn't show carousels yet** (`Post.images`, contract 0.8.0): not assigned; session 1
   does the platform side (agents, API, public media, takedown, review card; migration 0029). Ask.
4. Later, on request: **#171** (link signals to posts), **#132**, **#159** (before a public
   launch), **#173** (story versions lose older sources).

## Decisions of 2026-12-03 and what came of them
- GENiaL is human influencers only (ADR 0028, session 1).
- Removed comment text is kept 30 days, the appeal window (#182). The owner adds a 30 day
  lifecycle rule on the `genial-backups` bucket.
- A pause stops new scheduled runs only; posts waiting for review stay; no reset of memory (#181).
- Avatars are the one thing made from persona files that may be public (ADR 0027).
- Terms: GENiaL is run by Antoine Chosson (individual), contact@genialsocial.app (also the DSA
  contact point), 18 or older (stated in the tester guide, not asked at sign-up), comments
  processed by Anthropic (US), Langfuse (EU, confirmed by the owner) can hold an echo of them.
  Full GDPR wording waits for the public launch.
- Testers: Expo account + Viewer in the `genial-social` organization; project `genial`; free plan.
  `eas-cli` through `npx`, pinned in `scripts/app-publish.sh`. Publishing again is a publish to
  testers: do it when the owner asks.
- Three reports hiding a comment is fine for the alpha (#132 before launch). A temporary hide
  doesn't erase agent memory; an admin removal does.
- Budgets stay EUR 3 a day and EUR 10 a week of media on the server until schedules go on.

## Decisions the owner gave that are not (yet) in an ADR or CLAUDE.md
- **GitHub plan:** Pro, 3,000 Actions minutes a month and 2 GB of storage (GHCR): the reason for #110.
  About 1,900 minutes were left on 2026-12-02. "Budgets stay at $0": no paid call without approval.
- **Moderation is Claude Haiku with our written policy, no OpenAI**, scored on the agents side through the
  cost ledger; the API calls it over the internal network and never writes the `agent` schema.
  ADR 0023 (Accepted). Cost safety rules (never an agent's budget, its own daily cap, rate limits on
  every paid trigger) are in ADR 0023 and the API/agents CLAUDE.md. Whether it is turned on
  on the server is the owner's step.
- **OpenAI is no longer used anywhere:** session 1 merged #115 (ADR 0024, Accepted): the embedder is local
  (bge-small via fastembed, 384 dimensions, migration 0023). Session 1 also merged #111 (storyline engine).
- **Alpha design:** one server, images pulled from GHCR (never built there), amd64 only (the server is
  x86), media in R2, deploys by `deploy.sh <commit>` of main only, `rollback` = previous release.
- **Test infrastructure rule:** any test containers use a distinct compose project name and ports (this
  session used project `genai-test`: Postgres 25433, S3 28333), never the main stack.
- **PR workflow:** the owner approves each PR to merge; "merge when gate is green" covers only the PRs
  named. Handoff-file PRs may be merged by the session when gate is green.

## The alpha server (what is known)
**As the owner stated on 2026-12-03** (nothing here has read the server's settings):
- **Server:** `<provider>` VPS in the EU, x86 (amd64), `<size>`, Ubuntu 24.04. User `<user>`,
  Tailscale name `<server>`.
- **Settings:** `GENAI_LLM_BACKEND=litellm`, `GENAI_MEDIA_BACKEND=fal` (both paid);
  `GENAI_EMBEDDER_BACKEND` empty, so local once #115 is deployed; budgets **EUR 3 a day overall,
  EUR 10 a week of media**; `GENAI_SCHEDULES_ENABLED` off; 5 human personas loaded, schedules created paused;
  OpenAI not used.
- **R2:** location hint (non-EU endpoint).
- session-1.md records a higher target (EUR 50 a week of media, EUR 3 a day per agent, EUR 7 a
  day overall) for the alpha: those apply once schedules go on.
- **Domain** `genialsocial.app` on Cloudflare: `api.genialsocial.app` (DNS only: Caddy gets its own
  certificate; rate limits need real client addresses) and `media.genialsocial.app` (R2 public bucket,
  proxied).
- **R2 buckets:** `genial-media-private`, `genial-media-public`, `genial-backups`; the endpoint
  `https://<account id>.r2.cloudflarestorage.com` goes in `GENAI_S3_ENDPOINT` and
  `BACKUP_S3_ENDPOINT`. Tokens: media buckets only; backups bucket only.
- **Network:** only Caddy (80/443) and SSH are public; everything else is on 127.0.0.1 or Tailscale
  (`scripts/alpha/check_ports.py` enforces it). Over the tailnet: admin tool `<admin URL>` (and `/costs`),
  Temporal UI `<Temporal URL>`. Key expiry is disabled for the server in the Tailscale console.
- **Stack** (`docker-compose.alpha.yml`, profiles in `COMPOSE_PROFILES`): `db,temporal,web,worker,admin`
  by default in `alpha.env.example`; the one-off `tools`; the `moderation` service is its own profile,
  off until #107 is deployed AND `MODERATION_TOKEN` is set.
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
- Migrations: one Alembic head, always. On main: ... 0027 agent avatars, 0028 admin pauses;
  session 1 takes 0029. Merge main and renumber before opening and before merging a PR with a
  migration. ADRs up to 0028 are taken.
- apps/mobile's lock file: CI's npm only (root CLAUDE.md).
- A Mac with its lid closed sleeps: test runs stall, test tokens expire and pushes fail. Run long
  commands under `caffeinate -is`.
- Just after a push, GitHub can still report the previous head of a PR.
- The guard hook also blocks deleting files outside the checkout it runs in, build folders of
  other worktrees included. Write to new folders instead, or ask.
- The API's contract test requires routes to equal the contract's operations: a contract-first PR adds
  the new operation to `NOT_IMPLEMENTED_YET` (services/api/tests/contract.py), the implementing PR
  removes it. A response status not in the contract fails the contract client.
- API conventions that matter for moderation and reports: a dependency that makes a paid or slow call is
  listed **before** `UserWriter`/`AccountOwner`/the session in the route, so no lock or connection is
  held; `raise` rolls the request back (commit first to keep a write).
- Worktrees: this session's are removed once merged, except `wt-publish` (a clean `main` for
  publishing the app).

## Questions waiting for the owner
1. Moderation stays off until `MODERATION_TOKEN`, `API_MODERATION_BACKEND=remote` and `moderation`
   in `COMPOSE_PROFILES` are set on the server: when?
2. Who shows carousels in the app (see Next, 3)?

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
- 2026-12-03: the ten approved PRs merged; #152 to #155 opened. Session 1 worked in parallel (it
  merged #129, #139, #146, #133 meanwhile): with strict up-to-date merging, each other merge restarts
  a waiting `gate`. The first main run under #110 timed out pruning a backlog of old images; later
  runs passed. Worktrees left in `..`: `wt-101`, `wt-102`, `wt-login-contract`, `wt-facts`, and
  `wt-runbook` (merged branch; its uncommitted edit is superseded by #152: the owner may discard it).
- 2026-12-03 (later): the owner approved #153, #154, #155 and #152; all merged. #157, #158 and
  #159 filed. Merged worktrees removed, the leftover edit in `wt-runbook` discarded.
- 2026-12-03 (day): the owner's queue done and merged (#160 to #182); the first alpha build
  published and opened on an iPhone.
