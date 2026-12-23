# 0074: Moderation records are kept a year after the decision

- **Status:** Accepted
- **Date:** 2026-12-23
- **Source:** the owner's brief of 2026-12-23 (make the legal text true)

## Context

The privacy policy says reports and moderation decisions are kept "1 year after the decision".
Nothing deleted them: ADR 0023 kept the decision log for good (only an erased account's link and
reason went), and ADR 0047 called moderation rows an audit trail that is never deleted.

## Decision

services/api's hourly sweep deletes, a year (365 days) after the decision:

- **Reports** (`platform.reports`) whose `decided_at` is more than a year ago. A report nobody
  has decided yet stays until it is decided, then a year.
- **Decisions** (`platform.moderation_decisions`) made more than a year ago.
- **Restrictions** (`platform.restrictions`) that stopped mattering more than a year ago: a mute
  that ended, a restriction lifted on appeal, a hidden comment whose restriction is older than a
  year (its appeal window is 30 days) and has no open appeal.

**A ban in force is kept** as long as the account: deleting it would lift it. It goes with the
account, or a year after it is lifted.

## Alternatives

- **Delete bans too, after a year:** would let a banned person back in by waiting. A ban is
  what is being enforced, not a record of the past.
- **Anonymise instead of deleting:** the policy says deleted, and a count of old decisions is
  all anyone would keep; nobody reads it.

## Consequences

- The admin's moderation log and a user's page show one year at most. A repeat offender's
  older history is gone: the moderator sees only the last year.
- Amends ADR 0023 (the decision log is no longer kept for good) and ADR 0047 (moderation rows
  are deleted after a year, not kept as an audit trail).
- Backups hold deleted rows until they are deleted themselves (14 days; 30 at most).
