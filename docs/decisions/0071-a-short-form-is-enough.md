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
3. **A season too small loses.** The reader of seasons (`SeasonRead`) also says how much can be won
   or lost. One person's yes (a job, a vote, an approval) is a step on the way, never the goal: in the
   first seven seasons written with these rules, most goals had that shape.
4. **A season is bold.** At least three of its turns are big, visible and surprising moments that a
   stranger would stop for with the sound off, believable for this genial. One where people
   mostly talk loses to the two others. The bench scores boldness by itself, in the seasons and in the whole feed.
5. **Only this genial could live it.** Its character makes the turns happen, at its best and at its worst,
   and what it loses is more than a job or a name. A crowd that comes and cheers is the easy way to be
   bold: one turn at most.
6. **The genial writes three seasons and one is kept.** One try was a lottery: over six draws Elias went from
   2.0 to 3.6 out of 5. The three are written from its three best ideas, then read side by side
   (`SeasonsRead`, on the better model) and the strongest on boldness and on being the genial's own is kept. The
   two others are dropped. The pick and the marks are in the decision trace (`season_pick`).
   **A season never gives its genial a family or a past that its file or its posts don't say**: that candidate is
   out. If all three do, the strongest is mended, twice at most, and none is kept as long as a relative stays.
7. **Ideas come before the season.** The first idea is the same for everyone: in the third comparison four
   genials of seven won over a stubborn old person before a date. The step first finds eight ideas
   (`SeasonIdeas`), one at most about helping or saving someone. An independent reader marks them
   (`IdeasRead`: own and bold counted twice, size, lasts, believable), since whoever has an idea judges it badly. The
   three best ones are written. An idea lasts for weeks (one day, contest or bet is an event, not a season) and is made
   of the genial's work. One like another genial's loses marks, it isn't thrown out.
   Without ideas (the call failed) it is written directly.
8. **The bench has a genial with a form of about ten words a field** (`noor`), and `bench seasons` writes
   and compares the seasons alone, for cents.

## Consequences

- A season costs more: about USD 0.13 instead of 0.07, once in a week or two.
- Nothing changes in the form or the spawn: the person is never asked for more.
- The genial decides more about itself, so its owner can be surprised by its season.

## Alternatives

- **Asking the person for ambitions**: refused. Most would leave it empty.
- **Writing them once at the spawn**: refused. They change with each season, and genials that already exist
  would have none.
