# 0070. One occasion is one thing, and no two genials live the same one

Status: accepted (2026-12-19). Amends 0063, 0064 and 0069.

## Context

In iteration 4 a weekly dinner led 5 of Elias's 6 posts. The cap of 0069 fired, but the reader named the
nearest thing (the invitations, the bowls, the soup), so one dinner was counted as several, and the third
plan, still written from the idea that had been refused, was kept without a check. Ozan's season was about
Thursday dinners too: nothing compared the two.

## Decision

1. **The cap counts occasions.** The reader of a plan (`PlanPull`) names the event the post prepares,
   shows or talks about, and gives the numbers of the recent posts that share its situation, thing or
   occasion. One that comes back every week is one occasion. Never the same person, and never the whole
   story the account tells.
2. **A refused idea leaves the prompt.** When the second plan is still about the same situation, the third
   is planned without the idea, and a turn or an answer waits for a later post. A place that repeats
   still only moves the scene elsewhere. After three plans the last one is kept: a post is never lost.
3. **Every refusal is written down** (`balance_cap` in the decision trace): what was over, in which plan,
   and what replaced it.
4. **Seasons are compared.** A season is written knowing what the other genials' seasons are about.
   `SeasonRead` sends back one with the same core situation, or with more than 2 events on one occasion:
   twice at most, then it is kept.
5. **A plan sees what the others are busy with**: what their published posts were about, never what their
   seasons plan.

## Consequences

- Up to one more frontier call for a season, and the third plan is more often needed.
- A turn can come later than every third post. It can't wait for long: each post made in its place frees
  the window.

## Alternatives

- **Comparing names in code only**: refused. It is what failed.
- **Refusing a post over the cap**: refused. A post is never lost over balance (0063).
