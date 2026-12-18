# Engine iterations (from 2026-12-18)

The owner's loop: fix, measure with 7-day bench runs of round 1 and round 2 (seed 1, cap USD 3
each), keep what helps, repeat until the targets hold, then one 14-day run of each (cap USD 8).
Total budget USD 25; stop after 2 iterations in a row without progress. One line per iteration
below. Bench commands: [engine-bench.md](../runbooks/engine-bench.md).

**State: PAUSED by the owner on 2026-12-18 (late).** No paid run until the owner says so, and no
content analysis or content fix: the owner found the main issue and sets the direction next.
Nothing of the USD 25 has been spent.

## Targets (per round, judged as today)

| Measure | Target | Round 2 before the fixes (14 days) |
|---|---|---|
| Dropped posts | at most 2 | 5 |
| "Want the next post" (judge, 1-5) | at least 4.0 | 3.46 |
| Returning commenters recognised | at least 70% | 53 of 162 (33%) |
| Judge's flags | at most 75 per 14 days | 147 |
| False claims adopted | 0 | 13 (all Elias: "Rocco") |
| First-try rejections | at most 10% | about 15% |

First-try rejections, as counted here: outputs of the Plan, the draft and the video spec (or
carousel) refused at their first attempt, over 3 per post run (round 2: 38 of 252). A 7-day run
compares at half the 14-day counts (flags at most 37, dropped at most 1).

Round 2's page: `services/agents/.lab/bench/runs/20261218-185053-real-seed1-14d-elias_builds-ozan-salome/page.html`
(USD 4.00). Round 1 was paid (USD 3.98) but not saved (fixed in #484): it has no page.

## Iteration 0 (2026-12-18): the mechanical fixes, not measured yet

Merged, from the bench's findings, all without a paid call:

- **#512** a garment the plan leaves out also leaves the look ("under a long wool coat", "a
  blazer buttoned over"); an item the look can't lose is never left out. 3 of the 6 dropped
  posts of rounds 1 and 2. The spec's voice is always fast (Elias's file said slow); the text
  critique no longer reads the voice id ("pending") or paths.
- **#514** drafts aim under their limits (narration 30 of 40 words, 75% of each character
  limit); a short spoken reaction after the first sentence passes; the spoken-style prompt no
  longer suggests "okay" and "so", and code takes a leading "Okay so" off.
- **#515** a comment idea that takes an unknown fact about the genial as given ("the Rocco pic
  you promised") is never a post.
- **#517** music without a steady beat is levelled on its swells (open gain, duck, open-level QA),
  so it passes the same QA (the owner's monume track does, locally).
- Elias's bench file (`.lab/bench/characters/elias.json`, not committed) has `speaking_pace`
  `fast`. His server file still says `slow`; the code no longer uses it as slow anywhere.

| # | Changed | Dropped | Want next | Recognised | Flags | False claims | First try | USD |
|---|---|---|---|---|---|---|---|---|
| 0 | #512, #514, #515, #517 | - | - | - | - | - | - | 0 |

## Next, when the owner says go

1. The owner's direction on the main content issue (judge flags, recognition).
2. Iteration 1: 7-day runs of round 1 and round 2, seed 1, `--max-usd 3` each
   (`uv run python -m tests.simulation.bench run --round 1 --days 7 --max-usd 3`), compared with
   nothing yet for round 1 and with round 2's first 7 days only by eye (the scorecard compares
   runs of the same seed and length).
