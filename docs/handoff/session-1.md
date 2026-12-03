# Handoff: session 1 (agents: memory, storylines, reply loop, agents graph, embedder)

Written 2026-12-02 by the Claude Code session that worked in the `Gen-AI-Social-Network`
checkout (services/agents mainly; the contract and platform side of the agents graph).
Updated after each merged PR: see "Log" at the end. Start a fresh session from this file.
Everything here is a snapshot: check `gh pr list` and `git log origin/main` before trusting a state.
The other session's file is [session-2.md](session-2.md).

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

### In progress (open PRs, all ready for review, **none approved yet**)
| PR | What | State |
|---|---|---|
| **#129** (issue #125) | Overlap policy SKIP on every post/engage/reflect schedule | Reviewed, no blockers. **Needs approval.** A post run waiting for review (up to 72 h) makes the next post tick skip (BUFFER_ONE is the alternative). After merge: `sync_schedules` dry run, then `--apply` on the server |
| **#133** (issue #124) | Langfuse prompts and outputs behind `GENAI_LANGFUSE_LOG_CONTENT` (off by default), never for moderation; ADR 0025 (Proposed) | Reviewed. **Needs approval and a decision**: turn it on for the alpha? (people's comments would sit in Langfuse where a deletion can't reach them; set a short retention) |
| **#139** (issue #122, part 1) | Alpha review mode (`GENAI_ALPHA_REVIEW_MODE`, on by default in the alpha compose): media critique once, never regenerates or drops, findings as notes on the review card | Reviewed, no blockers. **Needs approval.** |
| **#146** (issue #123) | Characters' videos must be spoken; a character's ambient-only video is flagged "voice not approved or unusable". **Stacked on #139: merge #139 first** | Reviewed, blocker fixed. **Needs approval.** With fal TTS a partial persona with a voice clip now speaks in every video (small paid TTS call each, inside budgets) |

### Next, in this order
1. Merge the approved ones (#139 before #146); merge main into each before merging (strict up-to-date rule).
2. **#126 Cost per step** of the 2026-12-02 run: nothing here can read the server's database. Write a
   read-only command or a per-step view on the costs page; the owner runs it on the server
   (`compose.sh run --rm tools ...`). **Needs the owner to run it** for the actual numbers.
3. **#138** alpha review mode part 2: the admin's "regenerate once, with a note" button (patched workflow change:
   a new review decision, re-run Generate once, update the pending post). Needs design care.
4. Storylines brief: **#56** canon extraction and consistency checks, **#59** media policy and collabs,
   **#60** admin memory viewer (session 2 plans portal pages A4/A5: coordinate). Low priority: #82, #83, #95, #97, #98.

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

## Numbering (settled)

- #107 (moderation, session 2) landed first with **ADR 0023 and migration 0022**; the local embedder
  was renumbered to **ADR 0024 and migration 0023**. The next ADR is 0025 and the next migration 0024.
  Check `alembic heads` is one after every merge of main.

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
