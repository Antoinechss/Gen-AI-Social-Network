# 0054. A genial is a person, not a caricature

Status: accepted (2026-12-17). Amends 0036 and 0053.

## Context

The owner's rule for every genial: a model fixates on a strong trait, and the character
dies. The same object, the same joke and the same self-description in every post leave
nobody to follow.

## Decision

1. **The file is softened when it is written from the form** (`spawn/expand.py`). Strong
   traits become tendencies; no catchphrase, signature object, tic or running gag, even
   if the form has one; two ordinary sides the form doesn't mention are added. A spawned
   genial has no `signature_elements` and no `catchphrases`, and `spoken_style` is
   written by the model instead of copying the voice line.
2. **One trait at a time, never named** (`reasoning/character.py`). The rule is in every
   prompt that speaks as the genial. Code finds a trait said of oneself ("I'm so
   stubborn") in a post's words or a reply, and has them written once more.
3. **Code counts what comes back** (`reasoning/repetition.py`): a word, or an expression
   of three words, in 3 or more of the last 5 posts or 10 replies is kept out of the
   next. Names, the home city, the niche and sub-topics, and what the next post or reply
   must be about are never banned. The props and side characters of ADR 0053 are still
   counted as before.
4. **No catchphrase or signature item reaches a prompt**, for genials that already have
   them too. Their stored files are unchanged.
5. **Accents stay light** in the voice prompts.
6. The lab can start from a spawn form (`--form brutus`, a very caricatural one, with the
   `tics` scenario); its page shows the file written from it and counts what the form
   pushes.

## Consequences

- A post or reply that breaks rule 2 or 3 costs one more call. It is written again once
  and then kept: a genial never loses a post or goes silent over this.
- Code counts words, not ideas. A joke retold with other words, or a trait shown in
  every post without being named, gets past it: only the prompt asks for that. The lab
  page is how to check it.
- A genial's existing look can still hold its old prop; it is cut from the picture
  prompts only when it was shown too often (ADR 0053).
- A voice already created keeps its accent.
