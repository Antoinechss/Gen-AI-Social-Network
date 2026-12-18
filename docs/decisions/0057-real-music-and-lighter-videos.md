# 0057. Real music from a bank, and lighter videos

Status: accepted (2026-12-17). Amends 0046 (the generated afro-house stays as the fallback).

## Context

The generated music (ADR 0046) is the same genre under every video and costs a paid call per
track. The owner picked 68 real tracks by hand from Pixabay, one folder per mood, and
listened to a mix recipe they approve. Published videos are Kling's originals (6 to 9 Mbps,
20 to 27 MB for 25 s), heavy for phones.

## Decision

1. **A bank, imported by one command.** `python -m genai_social.music import FOLDER`
   reads folders named `1 party`, `2 sunny`, `3 funny`, `4 romantic`, `5 suspense`,
   `6 emotional`, `7 action` (the folder is the mood, the file name is kept as the source).
   A dry run unless `--apply`; repeatable (checksums); free and local. The tracks go to
   the private bucket only, in `agent.music_bank`, never in Git (the repository is public)
   and never served on their own.
2. **Analysis at import** (`music/bank.py`): tempo, first beat, loudness, true peak, the
   level of each bar, the strong sections after the first bars (the intro) and the best
   starts (a strong bar after quieter ones). A file that is not an MP3, can't be read, is
   too short or long, is silent, or has no steady beat is refused, with the reason.
3. **The choice is code.** The plan says a mood from what happens (closed list of 7).
   Code picks the track: none this genial used in its last 5 videos, none any genial used
   in the last 3; an empty mood takes the closest one (`[bank.closest]`); a constraint is
   relaxed rather than failing. The same for intros. Uses are in `agent.music_bank_uses`.
4. **The mix** (the owner's recipe, all in `[bank.mix]` of `config/music.toml`): final
   -14 LUFS, true peak under -1 dB. Nobody speaks: music at about -14.5 LUFS from the first
   frame. Someone speaks: 12 dB under the voice, low-passed around 1.4 kHz, down in 0.25 s
   and back up in 0.35 s. A strong beat lands on the first cut after a spoken part, where
   the music opens fully. It starts on a strong section, never on the track's intro, and
   fades out over 0.4 s. Speech is found on the real audio. The QA limits are updated for
   this mix (`[bank.qa]`): the old 15 dB separation would refuse it.
5. **Every post video has a moment of 3 to 5 s where nobody speaks and something happens**
   (the last shot, already silent): a plan rule and a limit in `config/media.toml`.
6. **Generated music is a fallback** behind `GENAI_MUSIC_SOURCE` (`bank` or `generated`);
   an empty bank falls back to the generated tracks. Music never fails a post (ADR 0046).
7. **Lighter videos.** As the last step, after the music mix, one encode for phones: H.264,
   720p, slow preset, about CRF 24, 2.5 Mbps at most, AAC 128k, faststart. The original
   stays private. Public media gets long cache headers (names are content-addressed, so a
   file never changes under its name). Intros and voice clips too. A free, repeatable
   command re-encodes the videos already made, with a dry run showing sizes before and
   after.

## Consequences

- The mix is built to a recipe approved by ear on other videos; the numbers here come from
  that recipe but were not listened to again by the engine session (it works without ears):
  tune them in the settings, not in code.
- A bank that is too small repeats tracks: with 68 tracks, a 5 and 3 video memory leaves
  enough in every mood but one that has fewer than about 9 tracks.
- A new migration (0055) adds the two tables.
