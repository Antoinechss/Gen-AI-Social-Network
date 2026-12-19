# 0065. Replies know the post

Status: accepted (2026-12-19). Amends 0053.

## Context

In the re-scored round 2 of the engine bench, genials recognised a returning person in 21% of the
replies where they could have (7 days), and "ignores people" was the second most frequent flag. The
reply prompt had the comments, the canon facts and the rule never to state anything new, but not the
post the comments were under. Asked about its own post, a genial could only dodge.

## Decision

1. **The reply prompt and the check of the replies get the post** (its caption, and what it says out
   loud when the story has it) and **what the story has told so far**: the turns that happened, the
   goal once something happened, the situation, the open questions, and the people already mentioned.
2. **What comes next stays out of the prompt**: the next turn, people who haven't appeared yet, and
   what someone wants or what is wrong with them. A reply can't give away what it wasn't given.
3. The genial answers what it is asked, never pretends to have forgotten its own post, and shows
   people it has met that it remembers what they said before. They now come first with questions and
   first-time commenters.
4. Replies are drafted on the `mid` tier instead of `cheap`.

What stays: a comment is never a fact (0050), and a reply states nothing new (0053). If the post or
the story can't be read, the replies are drafted without them.

## Alternatives

- **Letting replies invent small details**: refused. It is how false claims became facts.
- **Giving the whole story with a rule not to reveal it**: a rule can be broken, missing data can't.
