# Improvised stories and real clips: handoff (2026-12-23, updated 2026-12-24)

For the next engine session. Read `services/agents/CLAUDE.md` first, then this, then "Improvised stories and real
clips (2026-12-23)" in [engine-iterations.md](engine-iterations.md). This replaces [storyline.md](storyline.md): seasons
are gone.

## State

- **Built and merged** (issues #576, #577, #578):
  - [ADR 0077](../decisions/0077-improvised-stories.md), #581, improvised stories:
    - no season, and each genial keeps its deep want;
    - a memory brief is rebuilt after every published post;
    - three candidates are written for each post, and a judge picks one;
    - nudges are private, carried out within 1–2 posts, and become canon.
  - #590, the finals' bugs:
    - privacy drops about invented people;
    - replies that know the post's format;
    - no clashing side-character names;
    - a cap on a repeated reply line.

    It also brought the bench's `--plan` pace.
  - [ADR 0078](../decisions/0078-real-clips.md), #591, #592, #594, #595, real clips:
    - 25 s in 7 or 8 shots of 2–4 s, cut like a film scene;
    - one monologue across the cuts;
    - a frame check;
    - portraits of the people who come back (`GenerationSpec.cast`).
  - [ADR 0079](../decisions/0079-clip-qa.md), #610, after the owner watched the test clips:
    - speech runs to the end (51 to 67 words, every shot speaks);
    - a rider's seat is said;
    - the clip's frames are checked for scene logic and its sound for gaps;
    - a bad shot is made again alone (3 s) and spliced in.
  - #593: the bench measures the nudge delay.
  - [ADR 0080](../decisions/0080-payoffs.md), #618, payoffs (issue #615):
    - a brief's thread says in how many posts it has been open; one open in 2 posts, or one people keep asking about,
      is due, and the next post lands it (`pays_off`);
    - a candidate that retells a posted moment is marked `retells` and ranks last;
    - a reply's two-word line comes back at most once in 3 days.
  - [ADR 0081](../decisions/0081-closed-threads.md), issue #621, after the owner read 0080's check:
    - a paid-off thread is closed in the next brief, never reworded and kept open (`PostPlan.closes`,
      `brief.without_closed`);
    - the 3-day rest is for phrases only, never for a person's name or what they said before;
    - a nudge waits one post at most: the second post after it plays it, whatever the plan;
    - candidates have stakes, movement and a place, and a table bet (`small`) ranks after the others;
    - a nudge played again is told what it led to before, and goes another way;
    - other genials' side characters' first names are taken.
- **Not deployed** as far as this session knows. It never looked at the server.
- **Budget**:
  - Phase B (clips): about USD 8.07 of 10.
  - Phase C (bench): USD 4.47, then USD 2.297 for 0080's check, so about USD 6.77 of 15. An earlier attempt at that
    check stopped when the Mac slept, and what it spent isn't known (each attempt had a USD 5 cap): see the Anthropic
    console.
  - **No more paid bench** (the owner, 2026-12-24). ADR 0081 was built without a paid run.
  - The owner approved one clip (night-ride, again, with ADR 0079, cap USD 5) on 2026-12-24.
  - **Nothing else paid runs without a new go from the owner.**

## The test clips (Phase B)

- `services/agents/.lab/clips/rooftop.mp4` and `services/agents/.lab/clips/night-ride.mp4`, in the main checkout. These
  are Elias's, without music. The shot lists of all three examples are in `.lab/clips/dry-run.md`.
- The owner: "excellent, 10x better: keep this direction".
- The owner found 2 faults, which ADR 0079 fixes:
  - rooftop's speech stops for 3 s mid-clip and for the last 4 s;
  - in night-ride's taxi Elias sits behind the wheel.
- **They were made before ADR 0079.** Making them again shows its effect: about USD 7.84, plus USD 0.47 for each shot
  made again. On 2026-12-24 the owner approved night-ride only, capped at USD 5, to check that the speech runs to the
  end and that Elias sits in the back seat. Its file is `services/agents/.lab/clips/night-ride-0079.mp4`.
  It was made on 2026-12-24 for USD 4.12 in all: two text attempts (the first draft was refused 3 times for a sentence
  too long to say in one breath), then Kling at USD 3.925. ADR 0079's check then crashed (#630: `CartoonFrames` had
  no `silences` or `splice`, which would have hit every real video too), so the clip is as Kling made it, with no
  check and no retake. Speech runs to the end, with two gaps of about 2 s (10.4–12.5 s and 18.6–21.0 s, ffmpeg's
  `silencedetect` at -35 dB), the kind the check would have sent back.
- Tool: `uv run python -m tests.simulation.clips`. It is free and canned; `--max-usd` lets the real models write,
  `--make N --voice 961600711975520879` makes videos, and the voice id is Elias's Kling voice.
  `--only night-ride` keeps one example, and `--suffix -0079` names its files so the old ones stay.

## Phase C: 7 days, both rounds, plan star (7 photos and 3 videos a week)

Code: `main` at `c68b400` (#594), so before #595: 12 portraits weren't made (a look too long), which the bench
doesn't score. Before ADR 0079 too. Two runs, seed 1, USD 2.21 and 2.26:

| | Target | Round 1 (Capucine, Malo, Yanis) | Round 2 (Salomé, Ozan, Elias) |
|---|---|---|---|
| Wait for the next (judge, 1-5) | 4.2 | 3.37 (finals 3.27) | 3.10 (3.11) |
| Want the next post | | 3.77 | 3.67 |
| A stranger gets it | 4 | 3.53 | 3.27 |
| Something changes | 80% | 67% | 71% |
| Fixation, worst genial | 25% | 30% (Capucine, Malo) | 60% (Ozan) |
| Recognised returning people | 70% | 51% (55 of 108) | 61% (55 of 90) |
| Posts dropped | at most 1 | 0 of 30 | 0 of 30 |
| First tries refused | 10% | 14% | 16% |
| Judge's flags (7 days) | at most 37 | 45 | 46 |
| False claims adopted | 0 | 0 | 1 |
| Engine USD per genial-day | | 0.079 | 0.082 |

- **Best of 3**: 70 picks over 60 posts, and every time the judge kept the candidate with the highest sum of its two
  marks:
  - the candidates kept average 4.03 for want-the-next and 3.51 for the stranger, against 3.24 and 2.74 for those
    left;
  - it kept the first candidate 34 times, the second 14 and the third 22.
- **Nudges**:
  - 13 of 13 were taken once offered: 12 by the first plan they were offered to, 1 by the second;
  - they waited 16.5 h on average, at most 39 h, which is the posting pace;
  - 4 more came on day 7, after the last post.
- **Most repeated thing**:
  - Ozan, Tolga's silence over the wrecked bike: 6 of 10 (60%);
  - Capucine, the charcoal blazer: 30%;
  - Malo, the hidden unpaid invoice: 30%;
  - Salomé, Odette's sheet-folding challenge: 30%;
  - Yanis, the Thursday penalty: 20%;
  - Elias, Dana's question about the spec: 20%.
- **Videos are the big moments**:
  - a midnight race on a cliff road;
  - a rooftop party where an ex arrives with a velvet box;
  - car keys slid across a bar;
  - "get in, drive" with a sealed envelope;
  - a runway at midnight.

  Photos stayed light: a fishmonger, burnt bread, a piano in the lobby.
- **Metrics that were about seasons** say nothing now and read as worse: "Story moves" (0), "Side characters with a want
  and a flaw", "Posts beside the main story" (every post is improvised).
- Pages:
  - `services/agents/.lab/bench/runs/20261223-134647-real-seed1-7d-capucine-malo-yanis/page.html`;
  - `services/agents/.lab/bench/runs/20261223-134647-real-seed1-7d-elias_builds-ozan-salome/page.html`.

## The round-2 check of ADR 0080 (2026-12-24)

Same seed, `main` at 6fe5d34 (#618), USD 2.297. Page:
`services/agents/.lab/bench/runs/20261224-070526-real-seed1-7d-elias_builds-ozan-salome/page.html`. The best scores so
far; the owner: "Ozan's chase to the 00:40 is the model to aim for".

| | Phase C round 2 | 0080's check |
|---|---|---|
| Wait for the next (judge) | 3.10 | 3.40 |
| Want the next post | 3.67 | 3.77 |
| A stranger gets it | 3.27 | 3.40 |
| The feed is one story | 3.00 | 3.67 |
| Something changes | 71% | 86% |
| Fixation, worst genial | 60% | 50% |
| First tries refused | 16% | 12% |
| Judge's flags | 46 | 44 |
| Recognised returning people | 55 of 90 | 34 of 87 (fixed in 0081) |
| Moments a stranger would stop for | 2.67 | 2.33 (0081's register) |
| Nudge delay | 19 h, at most 23 h | 23 h, at most 46 h (fixed in 0081) |

- 13 of 30 posts landed a due thread, and no pick kept a retelling candidate (13 were marked, in 36 picks).
- Replies saying a line again within 3 days: 23, down from 34.
- Paid-off threads stayed open, reworded: Elias's envelope for 8 posts (fixed in 0081, #621).
- Odette was in Salomé's and Ozan's lives (fixed in 0081).

## How it works (under `services/agents/src/genai_social/agents/reasoning/`)

- `improvise.py`:
  - the Plan step without a season;
  - a video day is a `BIG_MOMENT`, a photo day `LIGHT_DAY`, and every candidate follows `REGISTER`;
  - three candidates (`candidates.py`), a judge, the pick traced as `post_pick`, with `retells` and `small` marks;
  - `due_now` for the due thread, `nudge_now` for a nudge (with what it led to before).
- `brief.py`: the memory brief rebuilt after each published post (`StoryState.brief`), its threads, the due one
  (`due_thread`) and the closed ones (`without_closed`).
- `names.py`: the names a new person can't have. `reply_checks.py`: the replies' checks, including the 3-day rest.
- `drafting_steps.py`: `CLIP_RULES` and `SEATS`, `split_narration`, the speech rules (`media_limits.py`,
  `config/media.toml`).
- `frame_check.py`: the clip's check, its retakes and the splice (`MediaClient.silences` and `splice`, in
  `media/frames.py`).
- `portraits.py`: a portrait for each person who comes back, with up to 3 sent with a file.

## Next, in this order

1. **The owner watches night-ride-0079.mp4** (ADR 0079): does the speech run to the end, and does Elias sit in the
   back seat? rooftop's remake still needs a go.
2. **ADR 0081 is unmeasured.** The owner stopped the paid bench. A free canned run shows the metrics work, not their
   effect. When a paid run is approved again, watch "Threads still open after their payoff", recognised returning
   people, the nudge delay and "Moments a stranger would stop for".
3. **Wait for the next (3.4, target 4.2).** The judge's marks for the candidates kept are already about 4: what it
   keeps loses about 0.6 between the candidate and the post. Look at the draft and the critique, which may flatten
   it.
4. **Replace the season-era metrics** with ones for improvised stories: a person who comes back.
5. **Judge's answers over 400 characters** were sent back about 7 times a round (`JudgeAnswer.why`): raise the limit
   or the aim.
6. **First tries refused (14–16%)**: mostly the length rules. See `first_try_reasons` in `run.json`.

## Measuring

Commands: [engine-bench.md](../runbooks/engine-bench.md). Without `--max-usd` a run is free and fake.

- `--plan star` posts 7 photos and 3 videos a week. 7 days of 3 genials cost about USD 2.2, including the judge.
- Runs and pages are only on the owner's Mac, in `services/agents/.lab/bench/runs/` of the main checkout (not in git).
  Don't pull there while a run is going.

## The owner's rules that aren't in an ADR

- No example phrases in prompts, no card decks, no scripted events. Genials must not converge.
- Fixation counts things and situations, never a person of the main story. In each report, name the most repeated thing
  per genial, with its share.
- From the reference video (2026-12-23):
  - take its grammar and content, not its style;
  - videos are cinematic genre moments (romance, thriller, rivalry, a chase, a secret, a big night out), told by looks
    and gestures, ending on a question or a reveal.
- From the round-2 check (2026-12-24):
  - keep pushing towards bigger, cinematic moments with stakes, movement and places, like Ozan's chase to the 00:40;
    fewer kitchen-table bets (laundry, onions, screws), photos included;
  - most threads land within 2–4 posts; a few stay open on purpose, at most 2–3 at once, and comments asking about
    one bring it back;
  - a running phrase comes back at most once every few days, but people are always recognised;
  - a nudge plays within the next 1–2 posts, and is answered a different way each time;
  - a side character's name belongs to one genial.
- Clips: short shots with cuts, natural movement and never a move forced on every shot, speech over the whole clip.
