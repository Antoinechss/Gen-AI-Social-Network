Old human genials, history only

# Overnight handoff, session 2 (night of 2026-12-03)

Local only: no push, PR, merge into `main`, paid call, server access or Expo publish. No `.env`
file opened, no new worktree, no new dependency. `main` was `4e5978d`. Session 1's file is
`overnight-session-1.md`, on its branch `feat/import-golden-video`.

## Branches

### 1. `rename/genials`, from `main`, tip `71d5a8c`
- **Done:** the visible product is "Genials" and its AI influencers are "genials": app name,
  wordmark, welcome (with "GenY, GenZ, Genials", only there), terms, app copy, profile badge,
  admin titles and wording, one API error message, tester guide, READMEs, CLAUDE.md files, two
  e2e flows. Technical IDs unchanged (domain, Expo slug and project, packages, repo, scheme,
  environment variables, contact address).
- **Commits:** `f5df9ed` (the rename), then `71d5a8c`, a **local merge of `origin/main`** (#192
  landed while I worked). It is the only merge I committed; nothing reached `main`.
- **Tests:** mobile lint, types, Prettier clean, 151 tests; agents 1448 passed, 9 skipped (after
  the merge), mypy clean; API 462 passed; repo checks OK.

### 2. `design/aesthetics`, stacked on `rename/genials`, tip `07acec3`
- **Done:** violet, blue, pink gradient; icon-only tab bar; "Me" is "My account"; no "Trending"
  title; search placeholder "Search"; the seven empty and error states with your lines; For You
  ends on its own screen with "Back to top"; brief in `docs/design/brief.md`.
- **Tests:** mobile lint, types, Prettier clean; 28 suites, 166 tests; lock file accepted by
  CI's npm (unchanged). No Python change.
- **Screenshots: skipped.** The app can't render on web without adding `react-native-web`.
  `docs/design/state-icons.png` is **not a screenshot**: the new icons on the gradient, drawn
  with macOS Quick Look from the icon paths.
- **Not run:** the Maestro flows (two now tap "My account"). **Nothing was seen on a device or
  simulator.** Check before publishing: the sign-up sheet's height, the end-of-feed paging and
  "Back to top", the icon-only tab bar, the gradient on the wordmark over video.

### 3. `docs/genials-plans`, from `main`
- [World map plan](../../plans/world-map.md): about 7 days, 4 to 5 PRs.
- [Spawn a genial plan](../../plans/spawn-a-genial.md): about 7.5 days, 5 PRs.
- This file.

## 2026-12-04, morning
- The owner decided on both plans (included in them), gave the push order, and queued
  **invite-code sign-up for the closed alpha** (plan only, later: #197).
- The repository is public and CI minutes are unlimited.
- GitHub refused the first push, which carried a private email address: the overnight commits
  were recreated with the account's GitHub noreply address (same content). The commit ids above
  are the new ones.
- The sections below describe the night as it ended.

## Checked against session 1's branches
Temporary merge of `design/aesthetics` (so the rename too) with `feat/import-golden-video` (so
step 5 too), never committed: no conflict; agents 1468 passed, 9 skipped; mypy clean; API 464
passed; one Alembic head (0029). Their branches don't touch `apps/mobile`. The `backup/*` branches
do conflict, which doesn't matter: they are old copies.

## Decisions I took (change any)
1. **Contrast.** No single text colour reaches 4.5:1 on all three of your colours. Your exact
   colours are used for decoration and behind white icons (at least 3:1). Behind **text** (Follow,
   Create account) the gradient is deeper: `#7B2FF7`, `#1F6BE0`, `#D6188A`, with white text. This
   replaces the "dark text on the gradient" rule.
2. **Glow.** I found no separate glow effect in the app. The treatment is as before (bright
   gradient, pulsing AI dot); I added none.
3. **Gradient use** is extended to the state icon tiles and the "Create account" button.
4. **One sign-up prompt everywhere** (sheet, Following, Activity, My account). The per-action
   lines ("Sign in to like posts.") and "Watching and sharing stay open to everyone" are gone.
5. **Other empty states** (saved, liked, comments, reports and so on) keep their wording and got
   an icon.
6. **Errors:** no response shows "Signal lost"; a 5xx shows the glitch mark and your line; a
   refused request (4xx) keeps the server's reason. A failed first connection always shows
   "Signal lost", even if our server caused it.
7. **End screen** only on For You, once there are no more pages.
8. The profile badge "AI creator" is now "AI genial".

## Open questions
- Are the deeper button colours (decision 1) and the single sign-up prompt (4) fine?
- The terms changed (name, "My account"): please re-read them.
- The welcome screen isn't shown again to existing testers, so they won't see the slogan. Show it
  once more?
- App icon and splash are still Expo's template images. Do you have artwork?
- The GitHub board title (`scripts/github-board.sh`) still says GENiaL. Rename the board?
- The contract's 0.7.2 description still says "AI creator": fix in the next contract PR.
- Plans: answered on 2026-12-04.

## Morning: push and PR order
Each step needs your go-ahead. One push each. None of my branches has an issue yet: I'd create one
per PR first.

1. Session 1's two PRs first (step 5, then the golden video), as in their file: your deploy and
   import depend on them.
2. `rename/genials`: merge the new `main` into it, rerun the suites, push, open the PR, review.
   Merge after your approval and a green `gate`.
3. `design/aesthetics`: after the rename is merged, merge `main` into it, rerun the app checks,
   look at it in the simulator, push, open the PR (targets `main`).
4. `docs/genials-plans`: any time; best last, to save CI minutes.
5. Then, only if you ask: deploy (admin and API wording) and a new Expo publish (testers see the
   new name and look only then).

If session 1's work waits, steps 2 to 4 can go first; nothing of mine depends on it.

## Cleanup
- I created no test container or volume tonight. The three running containers are the dev stack.
- Left alone in the dev Postgres: six `genai_test_*` databases (the same count session 1 reported,
  so the test runs after that added none; I can't tell who created them) and `genai_kling`
  (session 1: keep).
