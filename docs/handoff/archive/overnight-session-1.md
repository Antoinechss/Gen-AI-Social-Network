Old human genials, history only

# Overnight handoff, session 1 (night of 2026-12-03)

Local-only mode, from the merge of #192 on: no push, PR, merge, paid call or server access.
`main` was `4e5978d` when this was written. The older file is [session-1.md](session-1.md).

**2026-12-04, later: everything below is merged, deployed and done** (see the log in
[session-1.md](session-1.md)). This file is history.

**2026-12-04:** step 5 is merged (#193). The import was rebased, reviewed and fixed; the
sections below are updated where that changed them, the test counts and morning order are
the night's.

## Done before local-only mode

- #189 (step 3) and #192 (step 4) merged, each approved, after a green `gate`.
- #56 reopened with the note "real-model 14-day simulation (~$2) not run yet, pending my
  approval". No real-model run was made.

## Branches (all local, stacked in this order)

### 1. `feat/alpha-media-policy` (step 5), on `main`, tip `c2e000a`

- **Done:** replayed on main after step 4. One extra commit (`66fcd46`) restores a
  resolution that the replay lost: migration 0029 follows 0028. Handoff updated.
- **Tests** (at `66fcd46`; `c2e000a` only changes the handoff): ruff, format, mypy clean; one
  Alembic head (0029); agents 1458 passed, 9 skipped; API 464 passed; repo checks OK.
- **Not reviewed again:** the replay, and the merges of main made after step 5's review.

### 2. `feat/import-golden-video`, on step 5

- **Done:** `python -m genai_social.ops.golden_video FILE [--apply]`, the new
  `ImportedPostWorkflow` (registered in the worker), `config/golden_video.json`, tests, and
  the [runbook](../../runbooks/golden-video.md).
- **Tests** (at `6ad01f8`): ruff, format, mypy clean; one Alembic head (0029); agents 1468
  passed, 9 skipped; API 464 passed; repo checks (38) OK.
- **Not run:** the command itself, not even the dry run. It has never touched R2, a real
  model, the server or a real database outside the tests. The local golden file's SHA-256
  matches the reference.
- **Not reviewed:** the reviewer subagent hasn't seen this code (it needs a PR number).
- No migration, no contract change, no new dependency.

## Decisions taken without you (change any of them)

1. **A workflow of its own.** The admin can only approve a post that has a waiting Temporal
   run, so the import has `ImportedPostWorkflow`. `PostWorkflow` is untouched.
2. **Memory and story move on approval only** (ADR 0019: pending posts aren't canon). At
   import, only a first story state (if she has none) is written; the video calendar is left
   alone, as a claimed day makes her next post of that day a new paid video. "Episode 1" is in the post's angle, which her "published" memory event quotes.
3. **The media critique runs** (a paid frontier text call on frames; no media is generated):
   media is never submitted without it. If the video can't be viewed, nothing is submitted.
4. **Text steps:** DraftText, CanonCheck, SideCharacterCheck, TextCritique. No Plan (topic,
   angle, hook, hashtags `#SoloTravel #FirstTrip` and a rough caption are hand-written in
   `config/golden_video.json`), no ContinuityCheck or TopicDedup, no WriteSpec (the golden
   spec is stored as sent to fal, with the persona's reference images and voice).
5. **A text critique asking for another idea, other visuals or a second rewrite** can't be
   followed, so its findings stay on the review card, as does a side character that differs
   in the visuals. "Drop", or a canon contradiction that a new caption
   doesn't fix, submits nothing.
6. **Guards:** refuses unless she is paused in the admin; refuses fake LLM or media backends and local storage; refuses if she already
   has a pending or published video (`--even-with-videos` overrides); refuses a second
   import of the same video, whatever the first one's review said.
7. The review expires after 72 hours, like any post.

## Open questions

- Answered 2026-12-04: the server runs `GENAI_MEDIA_BACKEND=fal`; the review queue is empty
  and the old Livia tests were rejected or never published, so no `--even-with-videos`.
- Are the hand-written topic, angle and hashtags right?
- The import's text calls are estimated, not measured: under USD 0.20, under USD 0.50 if
  every check sends the caption back.
- #56 stays open until the real-model simulation (~$2) gets your approval.
- Local leftovers, all created before this session, so left alone: six `genai_test_*` databases
  in the dev Postgres, and `genai_kling` (the paid test's pending post: keep). No test
  containers or volumes were created tonight; the three running containers are the dev stack.
- The `backup/*-pre-rebase` branches can go once step 5 is merged.

## Morning: push and PR order

Each step needs your go-ahead; one push each, cancel any CI run at 25 minutes.

1. `git fetch`; if `main` moved, rebase `feat/alpha-media-policy` on it and rerun the suites.
2. Push `feat/alpha-media-policy`, open the step 5 PR. It must say: migration 0029 (one
   head); ADR 0029; the two comet media critique cases are deleted (they tested removed
   quality checks); it touches `services/api` (photo posts); accepted for the alpha: a
   Sunday video doesn't stop a Monday one, and if two personas pass the budget forecast at
   once, one post can be dropped instead of becoming a photo post (no cap can be exceeded).
3. After your approval and a green `gate`: merge (merge commit), delete the branch.
4. `git rebase --onto origin/main c2e000a feat/import-golden-video`, rerun the suites, push,
   open its PR (no issue yet: create one, or say none), run the reviewer subagent, fix.
5. After approval and a green `gate`: merge.
6. Deploy once, with both merged, following "After deploying" in
   [session-1.md](session-1.md): no post run of a removed persona in flight or waiting to
   generate; `GENAI_USD_TO_EUR=0.86`; budgets 6 / 15 / 45; remove `GENAI_ALPHA_REVIEW_MODE`;
   run the migrations; set `daily_budget_eur` to 6 in the five Drive `persona.json` files.
7. Import: [golden-video.md](../../runbooks/golden-video.md). Dry run first; `--apply` needs
   your approval (paid text calls).
