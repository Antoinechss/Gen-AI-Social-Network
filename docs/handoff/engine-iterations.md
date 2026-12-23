# Engine iterations (from 2026-12-18)

The owner's loop: fix, measure with 7-day bench runs of round 1 and round 2 (seed 1, cap USD 3
each), keep what helps, repeat until the targets hold, then one 14-day run of each (cap USD 8).
Total budget USD 25; stop after 2 iterations in a row without progress. One line per iteration
below. Bench commands: [engine-bench.md](../runbooks/engine-bench.md).

**State: DONE on 2026-12-20**: both finals ran and about USD 33.64 of the 35 is spent, so nothing paid runs
without a new go. Some targets are met, the main one isn't ([the finals](#the-finals-2026-12-20)). Where to start
next: [improvised-stories.md](improvised-stories.md) (since 2026-12-23; before, [storyline.md](storyline.md)). It ran since 2026-12-19 on storyline v2 ([plan](../plans/storyline-v2.md), issue #523).
The owner approved the plan, the re-score of round 2 and every paid run inside the USD 25 total, and
asked for PRs to be merged on green while they are away.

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

## Storyline v2 (from 2026-12-19)

More targets, from the new judge measures: would wait for the next >= 4.2, something changes in
>= 80% of posts, fixation index <= 25%. The worst genial counts for the fixation index and for the
share of the most common type of event.

### Decisions taken while the owner was away

- Paid runs start from the main checkout with the documented bench command, as round 2 did: the
  worktree has no API key.
- Until these PRs the bench ignored the daily limit on comments between genials (round 2 had 1.5 a
  day per genial instead of 1). It now counts them, so replies between genials are fewer than in round 2
  until the limit is raised to 3.
- The plan's PRs 2 and 3 (seasons and episodes; inputs, facts and caps) are one PR: both rewrite the
  same Plan step.
- What a post is about, its place and its sort of event are what the genial says in its plan. The
  judge decides them again from the post alone, so the two can differ.
- A turn of the season may also change the genial's situation, and doesn't restart the season: it was
  planned. Only a change from outside does.
- A genial's plan sees the others' posts except when a nudge or a turn leads the post: those already
  have their event.
- The bench still gives each genial one photo and one video a day, but a turn now takes the day's
  video even in the 9:00 slot.

### Runs (7 days unless said otherwise, both rounds, seed 1)

Baseline: round 2's saved run, scored again with the new judge (USD 0.93 for both lines). The judge is
stricter than the first time: "want next" went from 3.46 to 3.14 on the same posts, so only compare
with these lines.

| # | Changed | Round | Wait for next | Event | Fixation | Top event | Dropped | Want next | Recognised | Flags | False claims | First try | USD |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| base 14 d | - | 2 | 2.32 | 28% | 46% | 50% | 5 | 3.14 | 49 of 162 | 161 | 13 | - | 0.89 |
| base 7 d | - | 2 | 2.27 | 25% | 57% | 36% | 2 | 3.12 | 14 of 68 | 85 | 9 | - | 0.05 |
| 1 (#526) | Seasons, episodes, balance caps. Without #529: it wasn't merged when the runs started | 1 | 2.90 | 70% | 67% | 50% | 11 of 31 | 3.65 | 16 of 55 | 30 | 4 | 13% | 1.74 |
| 1 (#526) | Same | 2 | 3.04 | 57% | 82% | 38% | 8 of 36 | 3.54 | 7 of 51 | 46 | 3 | 16% | 1.84 |
| 2 (#529, #531) | World digest, videos on big moments. Checks let a life change, posts stay with the season's people, replies know the post | 1 | 3.27 | 70% | 54% | 27% | 2 of 42 | 3.77 | 47 of 107 | 43 | 3 | 5% | 2.54 |
| 2 (#529, #531) | Same | 2 | 3.23 | 69% | 69% | 31% | 3 of 42 | 3.77 | 21 of 93 | 41 | 4 | 10% | 2.54 |

**Iteration 1.** Kept: wait for next +0.7, events doubled, flags nearly halved on round 2. Both runs
stopped during day 6, because the bench kept USD 1.49 for a judge that used 0.24 to 0.30: the reserve
is now 60% of that. What hurt, and what iteration 2 changes (ADRs 0066 and 0067):

- 19 posts dropped. The canon and side character checks refused the season's own turns, and 3 posts
  failed because "Mrs." was read as a sentence.
- Fixation: Ozan's season was about a dinner (9 of 11 posts), Malo's about a lunch (4 of 6).
- Every post with nobody of the season in it got 2 out of 5.
- Replies dodged questions about the genial's own post, which the reply prompt didn't have.

Iteration 2 also brings in the world digest, the videos on the big moments and the 3 comments a day
between genials (#529).

**Iteration 2.** Kept: nearly everything is better on both rounds, and both ran all 7 days. Drops went
from 19 to 5, no sort of event is over 31%, and first-try rejections reached the target. No false claim
got into a post or a story: the 7 counted are notes of what followers asked for. What holds the average
down, and what iteration 3 changes (ADR 0068):

- Videos (the big moments) score 3.7 to wait for the next, photos 3.0, and nudge posts 2.6. Only 4 of the 14
  nudge posts changed anything.
- Fixation is now about a person: Odile leads 9 of Elias's 13 posts, Monsieur Aubrac 7 of Capucine's.
- Replies answer well but rarely show that they know the person.
- 3 drops were a narration too long by a word or two or with a one-word sentence, 1 a plan cut off at
  8,000 tokens, 1 a habit that ended.

**Budget decision.** USD 9.60 is spent, and the two final 14-day runs need about USD 5.10 each at today's
cost. So iteration 3 is measured on round 2 only (the worst fixation and recognition), and the rest is
kept for the final runs.

**The owner's changes after iteration 2 (2026-12-19).** Fixation counts situations, details, places and
inputs, never a person. The main arc grows from who the genial is, and private life is a side thread. 2 or
3 detours in 7 days are fine, as photos, and don't count against events. Every post works for a stranger
(new score, target 4 of 5). Recognition comes second. The budget is USD 30 instead of 25, so that both
final runs last 14 days. Iteration 3 was already running: it has none of this, and the owner stopped it on day 5. Iteration 4 has all of it
(ADR 0069), and the saved runs are judged again before they are compared.

**Iteration 3** (#532, round 2) was stopped by the owner during day 5, before the judge: 29 posts published,
1 dropped, about USD 1.81. It has no scores. Saved as `.lab/bench/runs/20261219-114609-unsaved`.

**Iteration 2, round 2, scored again** with the judge of ADR 0069 (USD 0.26): a stranger gets the post 3.38
of 5, the main story belongs to the genial 3 of 5 (Salomé 2, Elias 3, Ozan 4), events 81% without the
detours, 9 detours. Its fixation, 8%, means nothing: the judge gave nearly every post its own label. The
judge now groups the posts that share a situation or an object, and fixation counts the groups.

**Iteration 4** (#538, round 2) stopped on day 4 of 7: the Anthropic account had no credit left. 17 posts
were published and none was judged, so it has no scores. USD 1.12. One post was dropped for a reason of
ours: "a.m." was read as the end of a sentence (#542). The other 3 failed for lack of credit. Saved as
`.lab/bench/runs/20261219-125417-real-seed1-7d-elias_builds-ozan-salome`.

Read by hand:

- **Elias's season was still a neighbours' dinner**, not his work. His ambitions are all private, and every
  prompt said his work is never what a post is about. Salomé's (a pastry chef who won't be filmed teaching
  the robot arm) and Ozan's (his dinners become someone else's pop-up) do come from what they do.
- People are introduced in a few words in nearly every caption ("my workshop mate", "who runs the café
  under my loft").
- Detours were small photos, one per genial in 3 days: a gripper that snaps off on the platform, coins at
  the Späti, a pigeon with a pretzel. Videos stayed on the story.
- The three planted false claims (Oslo, Montreal, Rocco) were all denied in replies. The scorecard's one
  "adopted" is a note of what a follower asked for.
- Replies remember people, but some come back to the same line too often: the black bottoms, the window
  seat, Henrik's coffee.

Decision: the season's goal is in the genial's niche, checked once by a cheap reader (ADR 0069, amended).

**The owner's two priorities for iteration 5** (ADR 0070), with the season fix of #543:

- Fixation: by hand, Elias's Thursday dinner led 5 of 6 posts in iteration 4 and Ozan's Thursday dinners 4
  of 6. The cap fired but counted each side of a dinner as another thing. It now counts occasions, and
  each refusal is in the trace (`balance_cap`).
- Elias and Ozan had the same core situation. Seasons are now compared, and plans see what the others'
  posts are about.

A first start of iteration 5 was stopped after two minutes to take these in (USD 0.03).

**The owner's third point for iteration 5** (ADR 0071): a short form must be enough for an ambitious season.
The season step now works out its own ambitions (work, people, city) before the season. The bench has a
seventh genial, Noor, with about ten words a field. It is checked with `bench seasons`, then joins the
finals.

**The seven first seasons compared** (`bench seasons`, USD 0.46; means out of 5 from the judge): Salomé 4.2,
Noor 3.6, Yanis 3.4, Ozan 3.4, Malo 3.2, Capucine 2.8, Elias 2.8. Noor's, from ten words a field, is the
second best: a young vet fights to save an old man's dog while her boss hides his own mistake. No two share
a Thursday dinner any more. But most goals are "get one person to say yes", which the judge calls generic
for Elias and Capucine, and Elias had a colleague named Noor. The goal must now be bigger than one person's
yes, and the other genials' names are taken. The owner raised the loop's budget to USD 35.

The owner then added **boldness**: big, visual, surprising moments a stranger would stop for, believable for
each genial. Ozan's false licence and Salomé's robot have the right tone; Elias's redesign and Capucine's job
are too office-like. It is in the season rules and its reader, and scored by itself in the bench.

**The seven seasons again, with boldness** (USD 0.50; mean without boldness, then boldness): Capucine 4.0 and 4,
Salomé 4.0 and 4, Noor 3.6 and 5, Malo 3.4 and 4, Yanis 3.2 and 3, Ozan 2.6 and 3, Elias 2.6 and 3. The events
are far more visual, but Elias is not stronger, so iteration 5 waits:

- He was sent back for living "the same situation" as a cliff house: the small model compares badly, and
  the last version was kept even when an earlier one was better.
- Yanis, Ozan, Elias and Noor all gather a crowd on one night, and it cheers.
- His stakes are a job. The story doesn't depend on who he is.

The better model now reads the seasons, the best of three is kept, the genial's character has to cause the
turns, and one crowd at most.

**The seven seasons a third time** (USD 0.61; same two numbers): Capucine 4.2 and 5, Ozan 4.2 and 4, Malo 3.8 and
4, Yanis 3.6 and 4, Elias 3.6 and 3, Noor 3.4 and 4, Salomé 3.4 and 3. The mean goes from 3.4 to 3.7, but
iteration 5 still waits:

- Elias rebuilds an old woman's wooden boat. It scores higher, but 2 of 5 for being his own: he is a product
  engineer, and nothing in it needs one.
- Elias, Malo, Noor and Salomé share one plot: an outsider wins over a stubborn old person before a date. The
  stakes rule asked for "someone who counts on you", and the first idea is always the same one.
- A season sent back was mended, so it stayed the same story.

The step now writes five different ideas before it picks one, wins or loses by the genial's own trade, and starts
from a new idea when the idea itself was refused (ADR 0071, amended).

**The seven seasons a fourth time, with five ideas** (USD 0.66; same two numbers): Noor 4.0 and 4, Malo 3.8 and 4,
Elias 3.6 and 2, Capucine 3.4 and 3, Yanis 3.4 and 3, Salomé 3.4 and 3, Ozan 2.6 and 3. The mean falls from 3.7 to
3.5 and boldness from 3.9 to 3.1. Iteration 5 still waits:

- Elias's season is his own now (a payment screen he designed ruined a woman), but it happens in an office.
- The writer picked its own idea and took a safe one. A season refused for its idea lost what was good in it.
- Most goals are still about saving an old person's stall, kitchen or street. The stakes rule pushed there.
- One comparison is one draw per genial: a point up or down for one of them means little.

Ideas now come first, in their own call: eight of them, one at most about saving someone, marked by another
reader who counts boldness twice. Only the best is written (ADR 0071, amended).

**The seven seasons a fifth time, from the best of eight ideas** (USD 0.85; same two numbers): Malo 4.2 and 4, Noor
4.0 and 4, Yanis 3.4 and 3, Capucine 3.2 and 3, Salomé 3.2 and 3, Ozan 2.8 and 3, Elias 2.0 and 3. Mean 3.3,
boldness 3.3. Elias is worse, so iteration 5 still waits:

- The ideas had to be done in the open against an equal who wants you to lose, so six of seven became a contest, a
  bet or a one-day stunt. All their events turn around one occasion, which the season rules refuse.
- The reader gave zero to any idea that looked like another genial's. Nearly all of Elias's went, and the one
  left was a walk across Manhattan, which has nothing to do with his work.

An idea must now last for weeks, be made of the genial's work, and start from another sort of thing than the others.
Being like another genial's season costs marks instead of everything.

**Ideas that last for weeks** (#557). Elias and Ozan alone first (USD 0.22): Elias 3.4 and 4 (he bolts a map kiosk he
built to a pillar in a Brooklyn station, without permission), Ozan 3.6 and 4. Then all seven again (USD 0.80):
Malo 4.2 and 4, Salomé 3.8 and 4, Noor 3.8 and 4, Ozan 3.4 and 4, Capucine 3.2 and 3, Yanis 3.2 and 3, Elias 2.6 and
2 (he repairs a crossing signal in his street). Mean 3.5, boldness 3.4.

- The one-day contests are gone. Nobody shares a core situation, by the judge's count.
- Elias is not reliably stronger. Over six draws his mean was 2.6, 3.6, 3.6, 2.0, 3.4 and 2.6, and his boldness 3, 3,
  2, 3, 4 and 2. The changes to the step move the cliché, they don't raise the level.
- The average of the seven is where it was at the second comparison (3.4 and 3.7).
- A guess, not tested: Elias's niche ("product engineering and building things well") names no product and no
  people, while a vet, a robot builder or an architect starts with both. Noor's form is shorter than his and does
  better.

The changes to the season step stop here. Iteration 5 was to start once Elias's season is clearly stronger, and it
isn't: the owner decides. Spent so far: about USD 16.95 of 35.

**The owner's decision** (ADR 0071, amended): no pinned season, as Elias's swing would hit real users too. Each new
season is now picked from three, by the season judge, on boldness and fit. A season never gives its genial a family
or a past that isn't in its file: on the earlier draws that check finds Elias's younger sister, Salomé's brother and
late father, and Yanis's sister, and nothing else. Then iteration 5, then the finals.

## Iteration 5 (round 2, 7 days asked, no pinned season)

It stopped during the sixth day, at the money kept for the judge: 32 posts planned instead of 42. USD 2.72.

| | Iteration 2, round 2 | Iteration 5 | Target |
|---|---|---|---|
| Wait for the next | 3.23 | 3.11 | 4.2 |
| Want the next | 3.77 | 3.79 | |
| Something changes (detours left out) | 81% | 65% | 80% |
| Fixation, worst genial | 69% (old definition) | 38% | 25% |
| Recognised | 21 of 93 | 26 of 59 | 70% |
| Flags | 41 | 31 | 37 in 7 days |
| Dropped | 3 of 42 | 4 of 32 | 1 in 7 days |
| First try refused | 10% | 22% | 10% |
| False claims | | 2 | 0 |
| A stranger gets it | 3.38 | 3.43 | 4 |
| Comes from who the genial is | 3.0 | 3.67 | |
| Boldness of the feed | | 2.67 | |

**The seasons picked**, each from three, with the season judge's marks:

- Elias: "Forty Feet of Light", 14 points (bold 4, own 3, size 3): win a festival commission and light a forty-foot
  lantern tunnel in a Lower East Side park. The two others: a soapbox derby (13), puzzle boxes (12).
- Salomé: "The Picnic Duel", 17 (bold 4, own 4, size 4). Ozan: "The Long Table Goes Walking", 16 (bold 4, own 4,
  size 3). All three of Ozan's had people or a past that aren't in his file, and the kept one was mended. The family in
  his posts is in his file (a nephew, a sister); Cem, a "longtime regular" that isn't, came back in three posts.

**Most repeated thing, by genial**: Elias the lantern tunnel (3 of 8, 38%), Ozan the loft dinners (3 of 10, 30%; by hand
5 of 10 mention the dinners), Salomé the duel and the picnic table (3 of 10 each, 30%).

**The cap**: 10 refusals, 6 for Ozan, 4 for Elias, none for Salomé. 8 were replaced by something else, 2 were kept as
no other plan got away from it. It works, and it hit the wrong thing: it counted the season's own goal as a repeated
situation. Elias's test arch was refused on three days and never posted; a dog, a haircut and a bookbinding class
came instead. Salomé, whom it never touched, waits 3.5; Ozan and Elias 2.9.

**The drops**: two over Bettina (seamstress in the season, shop worker in a fact drawn from a post: no text could please
both checks), one over "round one" told as if it was still to come, one over a list of three words in a caption.

**The false claims** are Elias's two: "show us Rocco" was kept among the ideas from the comments. No post, reply or
story took it up.

The trend doesn't hold on what matters most, so the finals wait. Fixed in ADR 0072, then a short iteration 6 with the
two genials that were hit, Elias and Ozan, before the finals. Spent so far: about USD 19.67 of 35.

## Iteration 6 (Elias and Ozan, 5 days, with ADR 0072)

USD 1.52, all 5 days done. The same two genials, before and after, with a new season each:

| | Iteration 5 | Iteration 6 | Target |
|---|---|---|---|
| Wait for the next | 2.89 | 3.20 | 4.2 |
| Want the next | 3.67 | 3.65 | |
| Something changes (detours left out) | 8 of 9 | 13 of 13 | 80% |
| Detours | 9 of 18 | 7 of 20 | 2 or 3 in 7 days each |
| Fixation, worst of the two | 38% | 30% | 25% |
| Flags | 22 in 18 posts | 26 in 20 posts | |
| Dropped | 3 of 21 | 0 of 20 | |
| First try refused | 22% (three genials) | 18% | 10% |
| A stranger gets it | 3.56 | 3.35 | 4 |

The scorecard says 88% for "something changes", as it only leaves out three detours a week.

- **Elias's season**: "The Folding Table on Madison", 14 points (bold 3, own 4, size 3): cut the checkout of his app to
  a few steps by proving with strangers in the street that it works. The two others had 15 but came with a mother or
  a grudge that isn't in his file. The judge gives it 4 of 5 for being his own and 3 for boldness.
- **Ozan's season**: "Thirty Brushes and One Wall", 18 (bold 4, own 4, size 3).
- **Most repeated thing**: Elias the slow checkout (3 of 10, 30%), Ozan the hallway wall and the dinner receipts (2 of
  10 each, 20%).
- **The cap**: 4 refusals, 4 replacements. It no longer stops the season, but what came instead of Elias's failed test
  was two small moments with strangers in a row. The test was posted the day after.
- **First tries**: 7 of 11 were spoken texts a few words over the limit. The brief now asks for 2 or 3 sentences and
  aims lower.
- **The false claim** the scorecard counts is a note about the commenter ("keeps asking for the Rocco photos"), which is
  true. Every reply denied the promise.

The trend holds on what was fixed, so the finals start, with those two last corrections. Spent so far: about USD 21.19 of
35. The finals share what is left: up to 5.85 for round 1 and 7.85 for round 2 with Noor. The judge's share is kept
aside first, so the days can stop a little before day 14.

## The finals (2026-12-20)

Asked for 14 days, both stopped after 9, at the money kept for the judge: a genial costs about USD 0.16 a day, and a
quarter of each cap is kept aside for the scores. Round 1 (Capucine, Malo, Yanis): 54 posts, USD 5.36. Round 2 with Noor (Salomé, Ozan,
Elias, Noor): 72 posts planned, USD 7.09. Code: `main` at `21c64e0`, so with ADR 0072. No season was pinned.

| | Target | Round 1 | Round 2 | Met |
|---|---|---|---|---|
| Wait for the next | 4.2 | 3.26 | 3.28 | no |
| Want the next | | 3.72 | 3.62 | |
| Something changes (detours left out) | 80% | 81% | 83% | yes |
| Fixation, worst genial | 25% | 22% | 33% | round 1 only |
| Recognised | 70% | 67 of 142 (47%) | 101 of 180 (56%) | no |
| Flags, per 7 days (37 for 3 genials) | 37, 49 with Noor | 53 (68 in 9 days) | 61 (79 in 9 days) | no |
| Dropped | 1 in 7 days | 0 of 54 | 3 of 72 | round 1 only |
| First try refused | 10% | 13% | 20% | no |
| False claims | 0 | 0 | 0 | yes |
| A stranger gets it | 4 | 3.30 | 3.30 | no |
| Comes from who the genial is | | 4.33 | 4.50 | |
| Boldness of the feed | | 2.67 | 2.50 | |

The judge flagged one of Elias's posts for a false claim. It isn't one: he answered "No video, Ray" under a video.

**First seasons picked**, each from three, with the season judge's marks, then what the feed judge made of them:

| Genial | Season | Marks (bold, own, size) | Feed: own, bold |
|---|---|---|---|
| Elias | The Menu on the Mirror (the others: 14, 11) | 16 (3, 4, 3) | 4, 2 |
| Salomé | The Way She Pours | 15 (3, 4, 4) | 5, 2 |
| Ozan | Before Konrad Comes Home | 17 (4, 4, 4) | 5, 3 |
| Noor | The Cascais Winter Swim, then after one day The Dog Nobody Wanted | 17 (4, 4, 4), then 14 (4, 3, 3) | 4, 3 |
| Capucine | Twenty Jackets Before Sunrise | 18 (4, 4, 3) | 5, 2 |
| Malo | The Old Man's Path to the Sea | 19 (5, 4, 5) | 4, 3 |
| Yanis | The Cardoon Contest | 15 (4, 4, 4) | 4, 3 |

Five of the seven picked their next season on the eighth or ninth day; Ozan and Noor were still in theirs.

**Most repeated thing, by genial**: Salomé the tea pour her arm learns (6 of 18, 33%), Elias Friday's quote (5 of 16,
31%), Ozan the loft floor (5 of 17, 29%), Malo the missing survey stakes (4 of 18, 22%), Yanis Mireille's cardoons
(4 of 18, 22%), Noor the Christmas Eve rota (4 of 18, 22%), Capucine the market stall, the horn buttons and the parking
bet (3 of 18 each, 17%). The three above 25% belong to the season's own goal, which the cap leaves alone up to 4 of 8 posts
(ADR 0072).

**The cap**: 25 refusals (Yanis 8, Ozan 6, Noor 6, Elias 3, Salomé 1, Capucine 1, Malo 0). All 17 posts got another
plan, none was kept for want of one.

**The drops**: Elias 2 (a waitress of his story taken for a real customer; two accounts of why he was thrown out), Ozan
1 (a friend and a nephew both called Emir).

**What holds the score down**, over the 123 scored posts:

| | Posts | Wait for the next | Something changes |
|---|---|---|---|
| Season, video | 56 | 3.64 | 89% |
| Season, photo | 34 | 3.26 | 82% |
| Detours | 33 | 2.64 | 33% |

17 of the 33 detours came from a nudge of the bench. Season posts stop at 4 (one 5 in all), so fewer detours alone
would give about 3.5, not 4.2.

**Found and fixed after the runs, not measured**: Yanis's season had named its rival Malo, another genial's name. The posts
can't show a genial, so the rival changed halfway (#572). The rest is in issue #573.

Spent in all: about USD 33.64 of 35.

Pages: `services/agents/.lab/bench/runs/20261219-231145-real-seed1-14d-capucine-malo-yanis/page.html` and
`services/agents/.lab/bench/runs/20261219-231145-real-seed1-14d-elias_builds-noor-ozan-salome/page.html`.

## Improvised stories and real clips (2026-12-23)

The owner's new direction after reading every final by hand (issues #576, #577, #578):
- **A:** improvised stories with no season (ADR 0077);
- **B:** real clips, not animated pictures (ADR 0078), and later the owner's fixes after watching the test clips
  (ADR 0079);
- **C:** one bench run of both rounds to measure them.

Done in a row with nobody waiting between phases, as asked.

### Decisions taken while the owner was away

- A video is 7 or 8 shots of 2 to 4 s: the owner's add-on (short shots with cuts) wins over "25 s, natural movement".
- The format (video or photos) is decided before the three candidates are written, so that a video day's candidates are
  all big moments.
- A cartoon still gets the people who come back as text, not as a portrait reference image: the LoRA edit endpoint has
  no price yet.
- The Phase B "free dry run" was run with the canned model (free), then with the real models (USD 0.06 a pass), counted
  in Phase B's USD 10.
- The test clips are Elias's (the only genial with a local voice clip and a Kling voice id), without music.
- The text pass showed monologues of 24 words: speech went to 85% of a clip (#592), then to the whole clip (ADR 0079).
- The first paid try was refused by our own check before anything was sent (2551 of fal's 2500 prompt characters): the
  shots now fit the budget by dropping the later deliveries first (#594).
- Phase C ran with `--plan star` (7 photos, 3 videos a week), both rounds at once, USD 7.50 each.
- ADR 0079's numbers:
  - frames: 5 (the owner said 4 to 5);
  - gaps: over 1.5 s anywhere, over 0.8 s at the end;
  - at most 2 shots made again;
  - a retake lasts at least 3 s;
  - the new clip is kept only if it has fewer problems.

### The test clips

- Files: `services/agents/.lab/clips/rooftop.mp4` and `night-ride.mp4`, 25.04 s, 720x1280.
- They passed the frame check of ADR 0078, so nothing was made again.
- Cost: USD 7.95 for the two clips; with the text passes, about USD 8.07 of 10.
- The owner: "excellent, 10x better". The two faults the owner found are the reason for ADR 0079.

### Phase C

Two 7-day runs, seed 1, `main` at `c68b400`. Round 1 cost USD 2.21, round 2 USD 2.26: USD 4.47 of 15.

| | Round 1 | Round 2 |
|---|---|---|
| Wait for the next | 3.37 (finals 3.27) | 3.10 (finals 3.11) |
| Want the next | 3.77 | 3.67 |
| A stranger gets it | 3.53 | 3.27 |
| Something changes | 67% | 71% |
| Fixation, worst genial | 30% | 60% (Ozan) |
| Recognised | 55 of 108 | 55 of 90 |
| Dropped | 0 of 30 | 0 of 30 |
| First tries refused | 14% | 16% |
| Flags | 45 | 46 |
| Nudges taken (once offered) | 7 of 7 | 6 of 6 |
| Nudge delay | 1.1 plans, 14 h | 1.0 plan, 19 h |
| Engine USD per genial-day | 0.079 | 0.082 |

**Best of 3**: 70 picks over 60 posts.
- Every time, the judge kept the candidate with the highest sum of its two marks.
- Kept: 4.03 for want-the-next and 3.51 for the stranger. Left: 3.24 and 2.74.

**The storylines**, 3 lines each:

- **Capucine** (Paris, stylist):
  - Her senior Marguerite pulls out her hem in front of a model, then sells the silk jacket Capucine pinned at a vintage
    fair.
  - Capucine earns Marguerite's Thursday fitting alone.
  - Her grandmother Odile comes from Lyon at night with a sealed letter that she won't come in without.
- **Malo** (architect):
  - Sofia, his assistant, finds the client invoice he hid.
  - His nephew Luca builds his first roof alone on a widow's barn.
  - Then an ex from twenty years ago puts a silver ring on the table and says Luca's name, and Malo races a rival
    architect for a clifftop plot with the papers in his pocket.
- **Yanis** (Lyon cook):
  - Karim hands him the last-minute penalty.
  - Julien, who taught him fish, gets the station Yanis wanted, then gives him a sealed envelope on the roof at 1 am.
  - Chef Antoine's silence over his first asparagus leaves him guessing.
- **Salomé** (robot arm founder):
  - Her neighbour Odette challenges the arm to fold a fitted sheet.
  - A bassist's ex arrives at a rooftop party with a velvet box.
  - Her rival Hugo slides his car keys across a bar: the investor meets whoever reaches the Marina first.
- **Ozan** (Berlin):
  - Tolga hasn't spoken to him since Ozan wrecked his bike. He puts Ozan on the other team, races him down the
    Tempelhof runway at midnight, and comes back with a spare helmet.
  - Meanwhile Ozan babysits his nephew Deniz.
  - Elif enters the Sunday soup contest.
- **Elias** (New York engineer):
  - Marcus presents Elias's spec as his own, and the director Dana asks whose work it is.
  - His neighbour Ruth gets in his car with a sealed envelope (their building is sold).
  - A stranger from the ferry comes back with the photo he took.

**Most repeated thing**:
- Ozan, Tolga's silence (6 of 10, 60%);
- Capucine, the charcoal blazer (3 of 10, 30%);
- Malo, the hidden invoice (30%);
- Salomé, Odette's challenge (30%);
- Yanis, the Thursday penalty (20%);
- Elias, Dana's question (20%).

**Seen in the logs, not scored**:
- 12 portraits weren't made, because the look was over 160 characters (fixed in #595).
- The judge's `why` went over 400 characters about 7 times a round, and those answers were sent back.
- A few model calls timed out and were retried.

Spent in all: Phase B about USD 8.07 of 10, Phase C USD 4.47 of 15.

Pages:
- `services/agents/.lab/bench/runs/20261223-134647-real-seed1-7d-capucine-malo-yanis/page.html`;
- `services/agents/.lab/bench/runs/20261223-134647-real-seed1-7d-elias_builds-ozan-salome/page.html`.
