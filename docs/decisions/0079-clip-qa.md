# 0079. Clips: speech to the end, who sits where, and a check that remakes one shot

Status: accepted (2026-12-23). Amends 0046 and 0057 (a post video has no silent shot), 0078 (the frame check and its
retry).

## Context

The owner watched the first two real clips of ADR 0078 (Elias, "rooftop" and "night-ride") and kept the direction.
Three things were wrong:

- Rooftop's speech stopped for 3 s in the middle (11.8 to 14.8 s) and for the last 4 s (20.8 to 24.8 s): the silent
  last shot of ADR 0057, and a monologue too short for its shots.
- In night-ride's taxi shots Elias sits behind the steering wheel, as if he drove his own taxi.
- The frame check looked only for broken bodies, and its one retry made the whole clip again (USD 3.92).

## Decision

1. **Speech runs to the end.** A post video's monologue says 51 to 67 words in 25 s (`speech_share_min` 0.75,
   `speech_share_max` 1.0 at 2.7 words a second), and every shot speaks, the last line said over the final shot
   (`min_silent_shots` 0). The prompt aims at 58 words. A draft under 51 words is sent back. The music still runs under
   the whole video; the mix treats the voice as dense. The spawn intro keeps its own silent shot and 60% (spawn.toml).
2. **Who sits where.** The shot rules say: when someone rides a taxi, a car, a train or a plane, the shot says where
   they sit and who drives, and a passenger is never behind the wheel. Code also refuses a shot that puts someone in a
   vehicle without a seat (`seat_problem`), and sends it back to the model.
3. **The check of a made clip.**
   - **Frames:** 5 frames, each in the middle of an equal part of the clip (the owner asked for 4 to 5). Each is told
     which shot it falls in, with that shot's picture and line. One frontier call looks for broken bodies (ADR 0078)
     and for scene logic: a wrong seat, an object that jumps in or out of a hand, the main character's clothes or hair
     changing, a place or action that doesn't fit the line. Each problem names a fix.
   - **Sound:** with ffmpeg (`silencedetect`, under -35 dB). A quiet stretch over 1.5 s (`max_speech_gap_s`), or one
     over 0.8 s that runs to the end, is a problem of the shot it falls in.
4. **One fix-and-retry, of the bad shot only.**
   - **The retake:** each shot with a problem, at most 2 (the worst first), is made again as a short single take: its
     picture, the fix, its line, at least 3 s (Kling's shortest; a 2 s shot's first 2 s are used). It is sent with
     `retake`, which fal checks, so it is priced at about USD 0.47 for 3 s, not USD 3.92 for a new clip.
   - **The splice:** ffmpeg splices it into the clip, picture and sound, at the shot's place, so the clip stays 25 s.
   - **What is kept:** the new clip is checked again and kept if it has fewer problems. A retake the budget refuses
     keeps the first clip. Nothing is made a third time, and the review card says what was seen and done.

## Consequences

- A clip with problems costs about USD 0.47 to 0.94 more instead of USD 3.92, and its good shots are never lost.
- A retake's grain and tilt (the raw look) can differ a little from the rest of the clip. Its voice is the genial's
  own, but a new take, so a line can sound a little different from the lines around it.
- Shots between the 5 frames are not seen. Silence is measured on the sound as made, before the music.
- The checks themselves cost one frontier call per clip, two when a shot is made again.
