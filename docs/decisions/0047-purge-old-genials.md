# 0047: The old genials are purged, after an export

- **Status:** Accepted (the owner's decision of 2026-12-14), amends 0035, amended by 0074
- **Date:** 2026-12-14
- **Source:** issue #359 (the owner's request)

## Context

ADR 0035 archived the five human genials (livia_explores, mike_bali_surf, marcus_lim,
noah_mensah, freddy_onset) and said that nothing is deleted. The cartoon genials are live
(ADR 0034), the archive was reversible so that the move could be undone, and the owner now
wants these genials gone for good, together with the three early seed genials of the alpha
(fact_orbit, mira_moss, studio_hands), but with a full copy kept first: persona, memory and
story, posts with captions and comments, and every media file.

## Decision

- **`personas export HANDLE... --to DIR`** writes a genial's persona, every table row that
  carries its id (found, not listed: a table added later is included), its posts (caption,
  comments, media), its own comments, its costs, its assets and its schedules to a folder, with a
  manifest of counts and a `SHA256SUMS` file. It leaves out what says who a person is (user and
  device ids, emails) and vectors. A dry run (no `--apply`) lists counts and bytes.
- **`personas purge HANDLE... --export DIR --backup NAME`** deletes for good, and refuses unless
  the export verifies, what the database holds is still what the export recorded (posts,
  comments, files), a backup was made after the export, no workflow of the genial is
  running, and no genial is a person's (spawned) one. A dry run prints exact counts; `--apply`
  deletes: the Temporal schedules, then the rows in one transaction (the genial's comments on
  other posts, others' relationship rows that name it, the persona row, which cascades), then the
  files of the private bucket (listed from the export, the database no longer knows them), the
  public bucket (media sync), the assets folder, and the closed workflow histories. A run that
  stopped part way is repeated with the same command.
- **The handle is reserved**, in `platform.reserved_handles` (migration 0046), in the same
  transaction that deletes the genial. Sign-up and username changes (services/api) and new
  spawns refuse it, as an archived genial's handle was refused while its row existed.
- **The persona files leave the repository** (`services/agents/personas/`, and their manifest
  entries), or the next `personas sync` would load them again. They stay in Git history. The
  five human ones are kept as test data in `services/agents/tests/fixtures/personas/`, outside
  what `sync` reads.
- **`dev/seed.py` stays.** The three seed genials are also the fixtures of the e2e flows and the
  nightly run; only their rows on the alpha (and on a developer's database) are purged.
- Archiving stays, for what it is still used for (a spawned genial whose intro was refused
  twice).

## Alternatives

- Keep archiving: reversible, but the data stays on a server that is not a store of record,
  and the testers' comments stay in the database.
- A SQL script run by hand: no guard that a copy exists, no count to check, and a table added
  later is missed. The purge finds the tables itself, and a test refuses any foreign key that
  would block the delete.
- Soft-delete the personal data only: the posts and captions are the point of the archive, so
  it would keep what the purge is meant to remove.

## Consequences

- **What people did on these genials goes with them**: testers' comments, replies to the
  genials' comments, likes, saves, views and follows, and the genials' comments on other posts.
  The people stay. Their comments are in the export (username and text only), which is private.
- **Costs**: `agent.cost_events` keep their rows without a genial (they still count in totals);
  the per-genial detail is in each export's `costs.csv`. Moderation rows (decisions, reports)
  are an audit trail, and are never deleted: their target ids point at nothing.
- **Backups** taken before the purge still hold these genials until the nightly backups that
  contain them are deleted (14 days; the bucket's lifecycle rule at 30 days at the latest). The
  export is then the only copy. Langfuse traces and Drive are outside the database and the
  buckets, and are not touched.
- **The golden video** (livia_explores) no longer has a genial to post for: its leftovers are
  issue #360.
- A genial's id no longer exists, so any tool that kept it (a bookmark, a share link of the
  app) finds nothing: share links of the genial and its posts are deleted with it.
