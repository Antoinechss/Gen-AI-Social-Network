Old human genials, history only

# Handoff: session 2 (app, API, admin, hosting, CI)

Written 2026-12-07 by the Claude Code session that works in the `genial-hosting` checkout.
It replaces the 2026-12-02/03 version (see this file's history). Everything here is a
snapshot: check `gh pr list` and `git log origin/main` before trusting a state. The other
session's file is [session-1.md](session-1.md): the server, go-live, budgets and
schedules are recorded there.

## Current state: start here

**Session 2 is stopped, with nothing in progress and nothing queued.** Wait for the
owner's next request.

- Main was at `a482331` (#257). Migrations: one head, 0032.
- The alpha app was last published from `7a4272b` (#253, "captions and comments fixes").
  On 2026-12-07 the owner checked caption scroll, comments and the keyboard on their phone:
  all work. Nothing merged since changes the app (#257 is tests only).
- `d54c63c` was the server's release on 2026-12-06 (session-1.md). When deploying, take the
  latest main: GHCR keeps only the last 2 image versions.
- Invite codes are built and **off** (the owner's decision: sign-up stays open,
  membership of the Expo organization gates access). The app with the code field is
  published, so turning them on is a server setting (`API_SIGNUP_MODE`).
- The moderation service isn't run on the alpha (session-1.md).

### Done since 2026-12-05
- Invite codes: contract, API and admin, app (#234, #236, #238).
- Admin Today, "Coming up": per genial, the next post run, expected format, next idea and
  paused or skip status (#240). Not compared with the server's Temporal by this session.
- App: captions expand, comment names and `@handle`s open profiles (#242); world map polish
  (#249); captions scroll, comments sheet no longer cropped (#253); the slow map test
  (#254, #257).

### Open, and not to be started without the owner asking
- **#171**, **#173**, **#132**, **#159**: the owner said to leave them for later
  (#159 and #132 matter before a public launch).
- **#177**: until an Android phone opens the alpha build.
- **#204**: Dependabot alerts in apps/mobile.
- **#42**: the single-post screen's light top band is still there.
- A person's screen shows only username and join month: the contract has no public
  profile for people.

## Rules that decide how to work (see CLAUDE.md)

- One issue = one session = one PR. Never merge a PR without the owner's approval of that
  PR; "merge when green" covers the PRs named. Merge commit, then delete the branch.
  On 2026-12-03 the owner allowed the session to merge handoff-file PRs once `gate` is green.
- Publish the app only when the owner asks: it is a publish to testers.
- Never read a `.env` (the guard hook also blocks a masked read of one). Never
  `--no-verify`. No paid call without approval.
- The repository is **public**: no server names, addresses or provider details in files,
  PRs or issues.
- `main` is checked out in the other session's folder: don't touch it. Here, return to
  `git switch --detach origin/main`.
- Commit with the GitHub noreply address. The pre-commit hook runs the suites (minutes):
  commit in the background, under `caffeinate -ims`.
- Publishing: in the `wt-publish` worktree (next to this checkout), detach at
  `origin/main`, then `scripts/app-publish.sh "message"`.

## Gotchas learned

### The app
- **A scrolling list in a form sheet** (`presentation: 'formSheet'`):
  react-native-screens takes over a scroll view it finds among the screen's first children
  and resizes it natively. It cut the first comment, and some layouts showed a blank
  sheet. Keep the list in its own `collapsable={false}` box after the header
  (`app/posts/[postId]/comments.tsx`). Jest can't see this: check it in a simulator.
- **Globe tests with fake timers** also run every animation frame: jump the clock with
  `jest.setSystemTime` instead of advancing hours.

### The iOS simulator
- `open -a Simulator` can fail: use `show_simulator` in `scripts/simulator-lib.sh`.
- A device's first boot runs a data migration of several minutes; one on iOS 27.2 failed.
  An iPhone 17e on iOS 26.5 works. No iPhone SE is installed.
- There is no tool to tap or swipe. Open screens with
  `xcrun simctl openurl <udid> "exp://127.0.0.1:8081/--/<route>"` (after a cold start, open
  it a second time), and take `xcrun simctl io <udid> screenshot`. Say what wasn't tried by
  touch.
- For chosen data, put a small local server on Prism's port (4010) that answers a few
  paths and passes the rest to Prism on another port.

### GitHub and the checkout
- `gh pr edit` fails on this repository: use `gh api -X PATCH .../pulls/N -F body=@file`.
- A `gate` failure with a "cancelled" job and "higher priority waiting request" is not a
  real failure: a newer run is waiting.
- A new worktree needs `cd apps/mobile && npm ci` (with CI's npm, see CLAUDE.md) before the
  first commit.
- Test containers use their own compose project and ports (here `genai-test`: Postgres
  25433, S3 28333), never the main stack. The owner removes their volumes.
- The API's contract test needs routes to equal the contract's operations: a contract-first
  PR adds the operation to `NOT_IMPLEMENTED_YET` (services/api/tests/contract.py), the
  implementing PR removes it.
- In the API, list a dependency that makes a slow or paid call before the user and session
  dependencies; `raise` rolls the request back.
