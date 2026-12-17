# 0053. What the first lab run changed

Status: accepted (2026-12-17). Amends ADR 0050.

## Context

The first engine lab run (five days, one genial, real text models, USD 0.499) was a good
base, and showed where the story lost its thread. The owner asked for the fixes below.
All are rules in code: a prompt alone did not hold in that run.

## Decision

1. **What a nudge brings in comes back.** A published post that followed a nudge (in
   `always` mode) opens a follow-up in the story state (at most 3 are open). From the next
   day the plan comes back to the oldest one that is due, then every other day, so always
   within 3 days. The post that gives it its ending closes it, and the second return is its
   ending in any case. A nudge still comes first; a follow-up comes before an idea from the
   comments and before the outline. The topic repeat checks let it through. A run's last try
   does without it.

## Consequences

- A follow-up takes a post from the outline: the main story moves a little slower.
- The model decides what an ending is; code only decides when one is due.
- A story marked stale (something it was made from was deleted) drops its follow-ups.
