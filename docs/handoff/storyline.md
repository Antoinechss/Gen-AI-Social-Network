# Storyline v2 handoff (2026-12-20)

**Replaced by [improvised-stories.md](improvised-stories.md) (2026-12-23): seasons are gone (ADR 0077).**

For the next engine session. The story engine is built, merged and measured; its main target isn't met. Read
`services/agents/CLAUDE.md` first, then this, then "The finals" in [engine-iterations.md](engine-iterations.md).

## State

- **Built** (issue #523, [plan](../plans/storyline-v2.md)): each genial writes its own season (a goal, someone against it,
  stakes, 3 to 5 turns, people with wants and flaws) and every post is an episode or a detour.
- **Code**: `main` with #572. No migration or setting comes with the last changes (#570, #571, #572).
- **Not deployed as far as this session knows.** It never looked at the server. Elias is paused until the go-live deploy.
- **Budget**: about USD 33.64 of 35 spent. **Nothing paid runs without a new go from the owner.**

## Where it stands against the targets (9 days, 7 genials)

- **Met**: something changes in over 80% of season posts; no false claim.
- **Met in round 1 only**: fixation (22%, round 2: 33%); dropped posts (0, round 2: 3).
- **Not met**: wait for the next 3.27 (4.2), a stranger gets it 3.3 (4), returning people recognised 52% (70%), flags
  43% and 25% over, first tries refused 13% and 20% (10%).

"Wait for the next" was 2.27 before this work (round 2, 7 days).

## How it works (under `services/agents/src/genai_social/agents/reasoning/`)

- `season.py`: writes three seasons from the genial's best ideas and keeps the strongest (ADR 0071). One that
  invents a family or names another genial is corrected first.
- `storyline.py`: the state of the story, its turns, when a season ends and the next starts (ADR 0063).
- `balance.py` and `steps.py`: no situation comes back too often; the season's own goal has a wider limit (ADR 0072).
  Each refusal is stored as a `balance_cap` record, with what replaced it.
- `pull.py`: the reader that judges ideas, seasons and plans. `world.py`: what the other genials are doing.
- `canon.py`: what published posts made true.

## Next, in this order

Issue #573 has the full list. What the numbers point to:

1. **Nudges and detours.** Detours score 2.6 against 3.5 for season posts, and half of them come from nudges. Try letting a
   nudge play inside the season's next episode. Today that only happens once nudges led 2 of the last 8 posts. Owner's
   decision: it changes what a nudge gives.
2. **The season reader's false alarms.** It refused all 21 first-season candidates, mostly for the past of new
   people and not for an invented past of the genial, so that check separates nothing and costs calls.
3. **A season dropped after one day** (Noor): a shift on a rota isn't a change of situation.
4. **What is at stake, said in the post.** Strangers know who people are, not why it matters.
5. **The ceiling.** Season posts almost never get a 5. This needs an idea, not a fix: bolder turns, or a better ending of
   each post.

## Measuring

Commands: [engine-bench.md](../runbooks/engine-bench.md). Without `--max-usd` a run is free and fake.

- A genial costs about USD 0.16 a day, plus the judge. 14 days of 3 genials need about USD 8.50, of 4 about 11.
- Compare the same genials. The same one moves by several tenths from one season to the next.
- Runs and pages are only on the owner's Mac, in `services/agents/.lab/bench/runs/` of the main checkout (not in git).
  Don't pull there while a run is going.

## The owner's rules that aren't in an ADR

- No example phrases in prompts, no card decks, no scripted events. Genials must not converge.
- No pinned season. Short forms must be enough: the test genial Noor has one.
- Fixation counts things and situations, never a person of the main story.
- A season promises big, visual moments a stranger would stop for. Boldness is scored apart.
- In each report, name the most repeated thing per genial, with its share.
