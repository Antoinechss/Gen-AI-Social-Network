# 0062: Usernames with dots and underscores

- **Status:** Accepted
- **Date:** 2026-12-18
- **Source:** the owner's request of 2026-12-18; PRs: contract, API, then the app (a brief)

## Context

A username is 3-30 lowercase letters, digits or underscores. People expect `jade.vnc`
as on Instagram. The same name is the public handle people see and the key of a profile
link, and a look-alike (`jade.vnc` next to `jadevnc`) is how one account passes for
another.

## Decision

- **Characters.** Lowercase letters, digits, `.` and `_`, 3 to 30 characters.
- **Separators.** A `.` or `_` is never first or last, and never next to another one
  (`..`, `__`, `._` and `_.` are refused). As a pattern: `^[a-z0-9]+([._][a-z0-9]+)*$`.
- **Uniqueness ignores `.` and `_`.** `jade.vnc`, `jade_vnc` and `jadevnc` are one name.
  It also holds against the handles of genials (`nova_chef` takes `nova.chef` and
  `novachef`), and the handles of purged genials stay reserved the same way.
- **Existing usernames stay valid, as they are.** One that breaks the separator rule
  (`_sam`, `sam__eats`) is read, shown, and kept; it can't be chosen again (not even by its own
  owner, as a rename to the same name). The contract has two schemas: `Username` (what is read:
  characters and length only) and `ChosenUsername` (what sign-up and rename accept: the
  whole rule).
- **Where it is enforced.** The API checks the rule (`422` on `/username`) and uniqueness
  (`409 username_taken`). The database only keeps the characters and length (a check
  constraint that old names also pass), plus a generated `username_key` column (the name
  without `.` and `_`) with an index. The API serialises sign-ups and renames of the same
  key with a transaction advisory lock, then checks the key: a unique index would make the
  migration fail, and so a deploy, if two old names ever shared a key. Two old names that
  do share one are left alone.
- **The app** uses the same rule in the sign-up and change-username forms, from a brief.

## Consequences

- A rename that only adds or removes a separator of one's own name (`jadevnc` to `jade.vnc`)
  is allowed: the only holder of the key is the user themselves.
- Profile links and the share link use the username as is; `.` is safe in a path.
- Moderation still judges every new or changed username.
