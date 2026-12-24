# 0081. Closed threads, people recognised, nudges on time, bigger moments, names nobody shares

Status: accepted (2026-12-24). Amends 0077 and 0080.

## Context

The owner read the round-2 check of ADR 0080, run `20261224-070526` (Salomé, Ozan, Elias, 7 days, seed 1). It has the
best scores so far, and Ozan's chase to the 00:40 is the model to aim for. Six things are left, all free to fix (no
more paid bench):

1. A thread that was paid off stays in the brief, reworded, so its count keeps growing (#621). Elias's envelope
   stayed open for 8 posts, even though 4 posts paid off parts of it.
2. Fewer returning people were recognised: 34 of 87, down from 55 of 90. The 3-day rest of ADR 0080 also caught a
   person's name, the words of what they had said before, and their running joke.
3. A nudge waited 46 hours: on Ozan's day 5, the last try planned without it, so it played on day 6.
4. Too many small moments at a table: bets and tests over laundry, onions and screws. Photo days were told they
   "can stay light".
5. Salomé's two "something goes wrong" nudges both ended with an object dropped on the floor.
6. Odette was a side character in both Salomé's and Ozan's lives.

## Decision

1. **A paid-off thread is closed.**
   - The plan of a post that lands its due thread records which thread it was (`PostPlan.closes`, set by code), and
     so does its note (`PostNote.closes`).
   - The next brief is told those threads are closed and must not come back reworded. What grows out of one is a new
     thread, open in 1 post.
   - Code removes any thread that says the same thing in other words (`brief.same_thread`: at least 2 rare words in
     common, and at least half of the shorter thread's).
   - Only the posts since the last brief count. A new thread that comes back later starts again at 1 post.
2. **The 3-day rest is for repeated phrases only. It never stops a genial from recognising someone.**
   - A line that names the person, or uses words from what the two said before (their earlier comments and the
     genial's answers), is never a repeated line (`reply_checks.people_names`, `came_back`, `lines_lately`).
   - A running joke the genial played lately is still shown, as `you_played_lately`: the reply shows it knows the
     person another way.
   - The prompt says, every time, to greet the people the genial knows by name and come back to what they said
     before.
3. **A nudge waits one post at most.**
   - `NudgeHint.at` is when the owner sent it.
   - After a post has been published without it, the next plan plays it, even on the last try (`steps.waited`).
   - If that last try still fails, the post is lost rather than played without the nudge. So a nudge never reaches a
     third post.
4. **Bigger, cinematic moments.**
   - The candidates' rules (`improvise.REGISTER`) ask for stakes (what is lost if it goes wrong), movement (someone
     leaves, follows, arrives or runs out of time) and a place you can see.
   - A bet, test or challenge at a table, counter or kitchen is the smallest kind of event: at most one of the three
     candidates, and never two posts in a row.
   - The reader marks such a candidate `small`. Code ranks it after the others, though still above one that retells.
   - Photo days ask for a smaller moment than a video's, but still with stakes, movement and a place.
5. **A nudge played again goes another way.**
   - The nudge's prompt lists what the same nudge led to in the recent posts. This time it must be a different kind of
     thing, with other people and somewhere else.
   - Any nudge about something going wrong is told the trouble can come from a person, a place, the time or a
     choice, as often as from a thing.
6. **A side character's name belongs to one genial.**
   - Taken names (`names.names_taken`) now include the first names of the other genials' side characters
     (`names.others_cast`).
   - A plan that gives a new person one of those names is refused once. The candidates are shown the list (at most 40
     names).
   - Someone a story already knows keeps their name.
7. **The bench measures it.** A new metric counts the threads still open after their payoff: those the brief of the
   genial's next post still had open, in any words.

## Consequences

- A thread can now close too soon, when its payoff answered only part of it. The new brief can still open what's left
  as a new thread, open in 1 post.
- A nudge whose second post fails on every try costs that post. The genial posts again at its next run, with the
  nudge.
- The candidates' and plan's prompts grow by a few lines, plus one more story-store read per plan (each other genial's
  side characters).
- Briefs, notes and plans saved before this ADR read `closes` as empty, and nudges read before it have no time, so
  they keep the old last-try rule.
- No paid run measured this ADR: the owner stopped the paid bench after 0080's check.
