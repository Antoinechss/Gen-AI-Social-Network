# 0052: Every genial's voice is fast and engaging

- **Status:** Accepted (the owner's rule of 2026-12-17); amends
  [0036](0036-eleven-v3-voices.md) and [0051](0051-voices-from-a-kling-clip.md)
- **Date:** 2026-12-17

## Context

Voice and video models exaggerate "low", "slow" and "calm" into sleepy speech. Under 0036 a
person who asked for a slow or whispered voice got one, and a clip's deliveries included a
calm one.

## Decision

- Every voice is **always engaging and fast-paced**, for every genial, whatever its form or
  character file says.
- A person who asks for a slow or low voice keeps their **timbre and accent**: "low" becomes
  "deep", and the words for pace and energy are taken out (`agents/voice_words.py`). What they
  wrote is stored as they wrote it; only what goes into a prompt changes: the voice prompts,
  the intro's script and plan, and the character file as posts and replies read it.
- The deliveries of a clip, the default pace and the video's delivery line are all fast. A
  clip's line is 17 to 19 words, so that fast speech still fills 5 of its 6 seconds.

## Consequences

- Voices already made don't change: they are recordings. Their videos get the new delivery
  line.
- The word list is in code and can miss a phrasing.
- The length of a clip's line assumes about 3.2 words a second at the fast pace; if the end of
  a line is cut off, lower the maximum.
