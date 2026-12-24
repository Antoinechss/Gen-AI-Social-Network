# 0082: Voice clips last 10 s, and their line is checked before the clip is paid for

- **Status:** Accepted (the owner's decision of 2026-12-24, during the 5-day lab); amends
  [0051](0051-voices-from-a-kling-clip.md)
- **Date:** 2026-12-24
- **Source:** the lab's first real spawns ([lab-log.md](../handoff/lab-log.md))

## Context

ADR 0051 made a new genial's voice from a 6 s Kling clip of it speaking. A clip needs at least
5 s of speech: our own rule, and fal's `create-voice` takes 5 to 30 s. The line was 17 to 19
words, on the assumption that a fast voice says about 3.2 to 3.4 words a second.

In the lab's first two spawns, the model wrote 25, 29 and 30 words, three times out of three,
so the neutral fallback line (19 words) was used. Yanis's clip had under 5 s of speech and
couldn't be kept. Capucine's just passed our rule, and `create-voice` refused it (HTTP 422,
`input_value_error`); the spawn failed and its ticket was refunded. 19 words said in under 5 s
means the fast deliveries say about 3.8 words a second or more. A 6 s clip leaves no margin.

## Decision

1. **A clip lasts 10 s** (`config/spawn.toml` `[voice.clip] seconds`).
2. **Its line is 24 to 30 words**, and the prompt asks for exactly 27. The config states the
   pace the video model says a line at (`words_per_s`, 3.2 to 4 words a second), and refuses to
   load if the shortest line said at the fastest pace gives less speech than the keep rule, or
   if the longest said at the slowest doesn't fit in the clip. The fallback line must be in the
   range too.
3. **The keep rule is 6 s of speech**, 1 s over `create-voice`'s minimum.
4. **Code counts the words.** A line over the range loses its last whole sentences until it
   fits; one still outside the range goes back to the model with its count and how many words
   to cut or add.
5. **Before a clip is paid for**, the run's line is checked against the range. A line written
   for the 6 s clips is written again (one cheap call); a line that still can't fit stops the
   step before the clip.
6. **The cap of one spawn** (`GENAI_SPAWN_CAP_USD`) goes from 7.50 to 9.50 by default.

## Cost

A clip goes from USD 0.94 to 1.57 (10 s at 0.157 a second, `config/prices.toml`). A usual spawn
(one clip) goes from about USD 3.9 to 4.5; the worst case (three clips) from about 7.0 to 8.9,
hence the cap of 9.50. The hold kept at the pick (`GENAI_SPAWN_HOLD_USD`, 3.10) is for what
comes after the voice and doesn't change.

## Alternatives

- **Keep 6 s with a longer line:** Kling would cut the end of the line, or say it too fast; the
  speech would still be close to 5 s.
- **8 s:** 18 to 22 words, about 6 to 7 s of speech, a smaller margin, for USD 0.31 less a clip.
- **Lower the keep rule:** `create-voice` refuses under 5 s whatever our rule says.

## Consequences

- A server whose `.env` sets `GENAI_SPAWN_CAP_USD=7.50` keeps that value: change it to 9.50, or
  empty it, or a spawn's third clip waits for the pool.
- `words_per_s` is from one lab day. If clips still come back short, or the end of a line is
  cut, change it with the range and the config check will say whether they still agree.
- The clip's sample sent to `create-voice` is longer (7 to 9 s of speech), well inside its 30 s.
