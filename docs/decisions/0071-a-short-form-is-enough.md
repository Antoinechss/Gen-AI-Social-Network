# 0071. A short form is enough for a season

Status: accepted (2026-12-19). Amends 0063 and 0069.

## Context

People write short forms. "Product engineer, just moved to New York, wants to meet people" already holds
a job to prove oneself in, a city to conquer and people to meet, but the season only grew out of the
ambitions written in the character file. A thin file gave a thin season.

## Decision

1. **The genial works out its own ambitions first.** Before the season, the season step writes one
   ambition for its work, one for people and one for its city, each with what it costs to fail
   (`SeasonDraft.ambitions`). The file is a start, never a limit. They add no past and no relative.
2. **The biggest one, in what the genial does, is the season's goal.** The two others pull at it: private
   life and the city go on beside it as side threads.
3. **A season too small is sent back.** The reader of seasons (`SeasonRead`) also says how much can be won
   or lost. One person's yes (a job, a vote, an approval) is a step on the way, never the goal: in the
   first seven seasons written with these rules, most goals had that shape.
4. **A season is bold.** At least three of its turns are big, visible and surprising moments that a
   stranger would stop for with the sound off, believable for this genial. `SeasonRead` sends back one
   where people mostly talk. The bench scores boldness by itself, in the seasons and in the whole feed.
5. **The bench has a genial with a form of about ten words a field** (`noor`), and `bench seasons` writes
   and compares the seasons alone, for cents.

## Consequences

- Nothing changes in the form or the spawn: the person is never asked for more.
- The genial decides more about itself, so its owner can be surprised by its season.

## Alternatives

- **Asking the person for ambitions**: refused. Most would leave it empty.
- **Writing them once at the spawn**: refused. They change with each season, and genials that already exist
  would have none.
