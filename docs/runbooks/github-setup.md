# GitHub setup

## Protection of `main`

[branch-protection.json](../../.github/branch-protection.json) has the full settings. Every
change needs a PR, and the `gate` check must pass. Nobody, **including admins**, can push
directly, force-push or delete the branch. Merge commits are allowed. No approval is
required, because you can't approve your own PRs. (For Claude's PRs, see
[night-runner.md](night-runner.md).)

Everything except the required check was turned on on 2026-11-30. **Turn the check on after
`checks.yml` is merged into `main`:**

```sh
gh api -X PUT repos/{owner}/{repo}/branches/main/protection \
  --input .github/branch-protection.json
```

PRs opened before that don't have the `gate` check. Update them with `gh pr update-branch N`.

A branch must also be **up to date with `main`** before it merges (`strict`): CI then always
tests the result of the merge. Two PRs that are green alone can still break `main` together
(#50 and #62 did). This is also why pushes to `main` don't run the tests again: they only
build and publish the images (nightly.yml still runs everything). Without `strict`, turn
those tests back on in checks.yml. After another PR merges, update yours with `gh pr update-branch N` (or
merge `main` into it) and wait for `gate` again.

`gate` is the only required check because the others only run when their area changes. If a
required check doesn't run, GitHub blocks the PR forever. `gate` always runs, and fails if
any check that ran failed or was cancelled.

To see the settings: `gh api repos/{owner}/{repo}/branches/main/protection`.

## Board

It has five columns: Backlog, Ready, In progress, Review and Done. To create it and add
every open issue to Backlog:

```sh
gh auth refresh -s project   # once: it opens your browser
scripts/github-board.sh
```

It's safe to run again, to add new issues. Moving issues automatically, such as to Done when
they're closed, is set on GitHub, in the board's **Workflows** menu.

## Labels and milestones

- **Labels:** `bug`, `feature`, `perf`, `ui`, `money`, `docs`, `claude-ready` and `blocked`.
  GitHub's default labels are still there. Only the owner decides on `claude-ready`.
- **Milestones:** Demo week and Closed beta. They have no due dates yet.

`/triage` suggests labels, a size and a milestone for new issues.

## Paid live tests

The **Live tests (paid)** workflow only runs when you start it by hand, on `main`. You choose
the most it can spend (2 euros at most). It needs these secrets, with keys used only for
this, and a spending limit where the provider allows one:

```sh
gh secret set LIVE_ANTHROPIC_API_KEY
gh secret set LIVE_OPENAI_API_KEY
gh secret set LIVE_LANGFUSE_PUBLIC_KEY
gh secret set LIVE_LANGFUSE_SECRET_KEY
```

Each command asks for the value without showing it. If your Langfuse project isn't in the
EU region, also set the variable `LIVE_LANGFUSE_HOST`. These costs aren't in our ledger.

## Nightly run

It runs every night from `main`, and only uses fake models. If anything fails, it comments on
an issue called "Nightly checks failed". Its cost report uses **demo data**, because GitHub
can't reach your local database. For real costs, use `/cost-check`. This repo is private, so
the runs use your plan's included Actions minutes.
