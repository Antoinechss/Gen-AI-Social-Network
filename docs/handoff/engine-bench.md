# Engine handoff: the bench, round 1 and what's next (2026-12-18)

For the next engine session. Start with [engine.md](engine.md) (the engine itself), then this
(what changed on 2026-12-18). Paid runs always need the owner's go with the dry run first.
Where the iteration loop stands (paused, round 2's numbers, the fixes since):
[engine-iterations.md](engine-iterations.md).

## 1. Merged today

| PR | What |
|---|---|
| #480, #485, #482, #484 | The engine bench (`services/agents/tests/simulation/bench/`, [runbook](../runbooks/engine-bench.md)): character files, a synthetic crowd, seeded runs, a phone page and a scorecard per run, a Sonnet judge, play mode. #485 replaces #481 (GitHub closed it when its base branch was deleted). #484 is the runbook, the cache-saving report, the judge's reserve and a checkpoint (it may still be open: see below). |
| #483 | ADR 0059: the genial's system prompt is cached for 5 minutes, and cache reads and writes are priced as billed |
| #492 | **Every output field is sent as required.** Without it, every real Plan call failed ("Schema is too complex": 14 optional fields since ADR 0055/0057). Any server running main from after #463 without #492 plans nothing. |
| #498 | Music energy (ADR 0057 amended, migration 0059): calm, medium or high per bank track, measured at import, chosen with the mood |
| #502 | [docs/plans/meetings.md](../plans/meetings.md): two genials in one post, design only |

## 2. Round 1 (Capucine, Malo, Yanis; 14 days, seed 1): paid, but its page is lost

- It ran to the end with the judge: **USD 3.975** (plus 0.005 for a first start stopped by the
  Plan bug). Estimate 11.54: real runs cost about a third of the estimate, again.
- Then the cache report crashed (it priced a model without its provider) **before the record
  was saved**: no `run.json`, no page. Fixed in #484: the report can't fail a run any more, the
  record is saved as soon as the days are over and again after the judge (`*-unsaved` folder),
  and a test covers the report on a real ledger entry.
- What its log still shows: 84 post runs, 81 submitted, 1 dropped (the text critique asked to
  respec twice: the spec kept a blazer the plan had left out), 2 lost after 3 invalid drafts
  (narration over 40 words, a fragment). Outputs refused at the first attempt, most often: a VisualSpec shot
  rule (15), narration too long (5) or not one spoken monologue (4), the judge's "why" too long
  (5), caption length (3), "Okay so" as an opener (3). 212 replies. One canon extraction hit
  Sonnet's max output.
- **To do: rerun round 1** with the owner's go (USD 8 cap; the days stop at about USD 5.34 to
  keep USD 2.65 for the judge). Nothing else changed in the prompts since, so it stays
  comparable with later rounds.

## 3. Round 2 is ready (needs a go)

Salomé, Ozan, Elias (`elias_builds`, his file copied from the server to
`services/agents/.lab/bench/characters/elias.json`). Dry run, 14 days: 2,255 calls, estimate
USD 11.39 (Sonnet engine 8.13, judge 2.10, Haiku 1.16), real about 3.9. The owner wants the
caching follow-up (fixed instructions moved into the cached system prompt) only **after round
2**, measured on the same seed.

## 4. Joint video test (done, USD 1.88 of a USD 3 cap)

`services/agents/.lab/joint/joint.py` (not committed): Elias and Livia in one Kling 4.0 video,
2 elements, `voice_ids` = [Elias `961600711975520879`, Livia `962227598603078137`], 6 s at 720p.
Clips: `services/agents/.lab/joint/out/clip1.mp4` (sofa, chatting), `clip2.mp4` (cooking).
Faces held, no merging, each voice on its own genial in order (checked on frames and pitch, not
by ear). Problem: Livia looks like a child next to Elias. Details in the meetings note.
Elias's `persona.json` says `voice_id: "pending"`: the real id is in `agent.media_voices`.

## 5. Music energy

Dry run on `~/Music/genials-bank` (never in Git): 64 read, 4 refused (3 under 45 s, 1 with no
steady beat). Split per mood (calm / medium / high): action 0/4/5, emotional 1/3/0, funny 2/1/3,
party 1/6/3, romantic 4/4/3, sunny 6/4/4, suspense 4/6/0. The limits in `[bank.energy]` are
guesses until the owner listens; `import --energy NAME=LEVEL` overrides one file.

## 6. Waiting for the owner

1. Go for round 1 again (cap USD 8), then round 2 (same cap), then the 30-day run with all 6.
2. Listen to the two joint clips (voices), and answer the meetings note's 5 questions.
3. Listen to a few tracks per energy; tune `[bank.energy]` or override.
4. Deploy (later, "once the engine is locked"): the deploy must include #492, and migration
   0059 (energy). The music import comes after.

## 7. Traps met today

- A stacked PR is **closed** by GitHub when its base branch is deleted at merge: point the next
  PR at `main` before merging the one under it.
- `gh pr edit --base` fails (classic Projects); use `gh api -X PATCH repos/{owner}/{repo}/pulls/N -f base=main`.
- Under load (other sessions), the mobile jest in the pre-commit hook fails at random; the same
  suites pass alone. Retry later, never skip the hook.
- Never put a report or print after a paid run's work and before saving it.
