# Night runner: Claude on GitHub issues

When the owner comments `@claude` on an open issue that the owner wrote, labelled
`claude-ready`, Claude works on it on GitHub ([claude.yml](../../.github/workflows/claude.yml)) and can open a PR. It
handles one issue at a time, for up to 90 minutes or 80 turns. It only starts when you
comment, not on a schedule. To use it overnight, comment before you stop for the day.

**Each run is paid**, has no euro limit of its own, and isn't in our cost ledger. Use a key
with its own spending limit. Runs also use GitHub Actions minutes.

## Setup (owner only)

It stays off until you finish this.

1. **Install the app and add the key.** In Claude Code, in this repo, run
   `/install-github-app`. It installs the Claude GitHub App, saves the key as a secret and
   offers a PR with its own workflows. **Don't merge that PR**, and close it: `claude.yml`
   replaces it, with stricter rules. Use an API key with a spending limit. The secret must
   be `ANTHROPIC_API_KEY`. (To use a subscription instead, the secret is
   `CLAUDE_CODE_OAUTH_TOKEN`, and `claude.yml` must use `claude_code_oauth_token`.)
   You can do this by hand instead: install the
   [app](https://github.com/apps/claude) for this repo only, then run
   `gh secret set ANTHROPIC_API_KEY`.
2. **Make sure it can't merge.** See the next section. Don't skip this.
3. **Turn it on:** `gh variable set CLAUDE_ENABLED --body true`. To turn it off, set it to
   `false`.
4. **Try it** on a small issue. Check that it opened a PR, that CI ran on it, and that it
   couldn't merge it.

If Claude only leaves a link to open the PR, use it. CI then runs as usual.

## Why instructions aren't enough

The workflow tells Claude never to merge and blocks the usual commands for it. Those are
**not a security boundary**. The app needs write access to push its branch, and that's also
enough to merge a PR once its checks pass. Only a GitHub rule can prevent it.

`main`'s protection can't require your approval for every PR, because you can't approve
your own. Add this **second** rule: every PR needs a code owner's approval, but a repo admin
can bypass that on a PR. The Claude app isn't an admin, so it can't.

```sh
gh api -X POST repos/{owner}/{repo}/rulesets --input .github/rulesets/owner-approval.json
```

After that, approve Claude's PRs as usual. To merge **your own** PRs, use GitHub's bypass
option, or `gh pr merge --admin`. This only bypasses the approval rule: `main`'s protection
also applies to admins, so CI must still pass. **This rule hasn't been tested yet.** Test it
in step 4 before relying on it.

Claude sessions on your Mac use **your** GitHub account, so no GitHub rule can stop them from
merging. They follow CLAUDE.md, which says never to merge their own PR without your approval.

## Write good issues

- Only label an issue `claude-ready` if its goal and acceptance criteria are clear.
  `/triage` can suggest that. Issues and comments are instructions to Claude, so read them
  first, especially text copied from elsewhere.
- Don't use it for anything that needs secrets, paid calls, your own database or the iOS
  simulator. It doesn't have them.
