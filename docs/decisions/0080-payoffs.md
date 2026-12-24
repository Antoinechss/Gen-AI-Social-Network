# 0080. Payoffs: an open thread lands within a few posts, a posted moment is never told again, a reply's line rests

Status: accepted (2026-12-23). Amends 0053, 0069 and 0077. Amended by 0081.

## Context

The owner read the Phase C page of round 2 (Salomé, Ozan, Elias). The improvised engine is a clear step up, but:

- Most mini-scenarios were left hanging: the velvet box, the glasses, Odette's rematch and the Marina race. Viewers
  aren't rewarded.
- A scene was posted twice. Salomé's photo of day 4 tells again the velvet box arrival of the video of day 2, and her
  photo of day 5 the car keys of the video before it.
- Replies recycle the same lines: "velvet box queue", "no Oslo", "smug face", "the chair stays warm". The cap of #590
  only looks at the last 10 replies and at runs of 4 words, so a 2-word line, or one that comes back the next day,
  passes.

## Decision

1. **A thread lands within 2 to 4 posts.** The brief's open threads (at most 3, oldest first) each say in how many
   posts they have been open (`BriefThread.posts`), and at most one is kept open on purpose (`kept_open`; code keeps
   the first one only). A thread open in 2 posts or more is **due**. Without a nudge in play, every candidate of the
   next post lands it, each in its own way: a reveal, a win, a failure or a choice. The plan says how in `pays_off`,
   and a plan without it is refused once. When 3 threads are open and none is due, the next post opens nothing new.
   A thread the posts landed leaves the brief.
2. **People asking bring a thread back.** If the comments' idea (0050) was raised by 2 people or more and shares a
   word that says what a thread is about, that thread is due, even one kept open on purpose. A nudge brings one back
   as before. Code matches the words, and the plan is only told that people keep asking: the idea's own words reach
   it only when there is room for an idea (one post in `GENAI_IDEA_EVERY`, 0050).
3. **A posted moment is never told again.** The candidates' rules say each one starts after where the last post ended
   and moves the moment forward, never showing again the same arrival, meeting or reveal, not in photos and not from
   another angle. The reader sees the brief's last posts and marks a candidate that retells one (`retells`). Code
   keeps such a candidate only if all three do.
4. **A reply's line comes back at most once in 3 days.** This amends 0053 and 0069:
   - A line is two words together, where neither is a word that only holds a sentence together and one says
     something (`repetition.word_pairs`).
   - A reply whose line was in any reply of the last 3 days is drafted again, unless the post's words, the comment it
     answers or the commenter's name say it.
   - The prompt names the lines said more than once in those days.
   - A commenter's running joke (0069) isn't offered while the genial has played it in the last 3 days, and it comes
     back in new words.

   A stock line ("good question", "fingers crossed") is a recycled line too. On the Phase C runs this rule would have
   sent back about 1 reply in 6.
5. **The bench measures it:**
   - posts that landed a due thread;
   - the most threads open at once, and the longest one stayed open;
   - candidates that retold a moment, and how many were kept;
   - replies that said a line again within 3 days.

## Consequences

- A post can be refused once more (no payoff when one is due). That costs one more mid call, and only on those posts.
- Replies are drafted again more often: about 1 in 6 on the Phase C runs, in one call per batch, under the daily reply
  cap.
- A brief saved before this ADR reads its threads as plain lines: they count as open in 1 post.
- Threads are rewritten by the model in each brief. The page's "open" and "landed or dropped" lines compare their
  words, so a reworded thread shows as both.
