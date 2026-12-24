# 0083: The music ducks as deep as its QA needs, and opens at the QA's level

- **Status:** Accepted (lab fix of 2026-12-24); amends
  [0057](0057-real-music-and-lighter-videos.md)
- **Date:** 2026-12-24
- **Source:** the lab's first real spawns ([lab-log.md](../handoff/lab-log.md))

## Context

ADR 0057's recipe puts the music 12 dB under the voice's median while someone speaks, and at
-14.5 LUFS where nobody does. On the lab's first intro every track was refused:
bombinsound-vlog, monume-gameplay and kulakovka-positive-funk all had their open music under
-16.5 dB and a worst window 3.6 to 5.1 dB over the music (the QA wants 7).

- **Duck:** our videos speak almost everywhere, and Kling's voice has soft words and breaths 10
  to 13 dB under its median. With the music 12 dB under the median, those windows are
  0 dB or less over the music. Measured locally on a real intro and the lab's 25 s clips, the
  QA needs the music 20 to 22 dB under the median (29 dB on a clip with a whispered stretch).
- **Open level:** the music was levelled on its whole window's LUFS, then the final gain to -14
  LUFS moved it again. The QA measures something else: the mean of its 400 ms levels on the open
  stretches only, after that gain. On a track whose open stretch is a quieter bar, that is 2 to
  10 dB lower.

The QA's limits stay as they are.

## Decision

- **The duck is planned on the QA's own measure** (`bankmix.plan_duck`). It uses the voice's
  400 ms windows that the QA counts and the low-passed track under them. The recipe's 12 dB goes
  lower until the mean and the worst 5% pass with `margin_db` (1 dB) to spare. It never goes
  further than `duck_floor_below_voice_db` (24 dB) under the voice's median, so the music is
  still heard.
- **Short dips** go where a window is still under the worst window's limit (a soft word): the
  music dips there, by `dip_max_db` (12 dB) at most, with 50 ms ramps, so the worst window passes
  too. If the floor held the bed up, the dips aim at the worst 5% limit instead. The gains move
  every 10 ms (ffmpeg's frames of a WAV file last 100 ms).
- **Where the music is open between spoken parts**, it is levelled on those stretches as the QA
  measures them, after the final gain (the loop that finds that gain levels it again each time).
  The working files are float, so the music raised to that level never clips. A video nobody
  speaks in is levelled as before.
- The retries stay: each takes the planned duck 2, then 4 dB lower.

## Consequences

- Locally, all 3 of the lab's tracks pass on the first mix, under the real intro and under the
  25 s clips. Under the intro the music is about 20 dB under the voice's median, not 12.
- Under a voice with a whispered stretch the music moves with it: it dips for a few hundred ms.
  Under talk that's hard to hear, but the owner should listen to the first intros.
- The true peak of a mix whose open stretch was raised is close to its limit (-1.1 to -1.3
  dBFS against -1.0, locally). If the QA refuses one for its peak, the cue is in the worker's
  log ("music mix refused").
