# 0057. Real music from a bank, and lighter videos

Status: accepted (2026-12-17), amended 2026-12-18 (energy, below), amended by [0079](0079-clip-qa.md) (a post video has no silent shot) and [0083](0083-music-ducks-as-deep-as-its-qa-needs.md) (the duck goes as deep as the QA needs). Amends 0046 (the generated
afro-house stays as the fallback).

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

## Amendment (2026-12-18): energy

A mood alone puts a peak moment and an after-party under the same track. The owner asked for an
energy level next to the mood, measured, never labelled by hand.

- **At import** every track gets an energy, `calm`, `medium` or `high`, from its measured tempo
  and the mean level of its strong sections (`music/bank.py` `strong_db`). Each counts a point:
  -1 under its calm limit, +1 from its high limit (`[bank.energy]` in `config/music.toml`:
  under 95 BPM / from 125 BPM, under -16 dB / from -11 dB). Below 0 is calm, above 0 high, else
  medium. The dry run prints each file's tempo, strong level and energy, and the split per mood.
  `import FOLDER --energy NAME=LEVEL` overrides one file, also one already in the bank.
  `agent.music_bank.energy` stores it (migration 0059); a track imported before has NULL and is
  measured when it is read.
- **The plan** says `music_energy` next to `music` (closed list of 3), from what happens in the
  scene, like the mood. Code still picks the track.
- **The choice** takes the mood and the energy first, then the nearest energy in the same mood
  (the lower one on a tie), then the closest mood (`[bank.closest]`), nearest energy first, each
  time with the same rotation (5 and 3 videos) and the same relaxing. Without an energy (the
  intro, plans from before) every energy is as good, as before.
- The first dry run on the owner's 68 tracks: 64 read (4 refused as before), and the split per
  mood is in the PR. The limits are guesses until the owner has listened: tune them in
  `[bank.energy]`, or override a file.

## Amendment (2026-12-18): tracks without a steady beat

The owner's bank has slow, beatless pieces (dramatic hits, swells, free tempo) that the import
refused because the beat analysis finds no strong section. They suit two moods, so:

- **Only `emotional` and `suspense`** take such a track (`[bank.no_beat] moods`). In any other
  mood it is still refused, and the reason now says which moods would take it.
- **Its level is read in 0.5 s blocks** instead of bars, stored in `bar_db` with `bpm` = 0 (no
  migration). Its intro is its first `intro_s` (8 s), and all of it after the intro counts as
  its strong section.
- **Its starts are swells:** a block at least `swell_db` (6 dB) louder than the mean of the 2 s
  before it, biggest rise first, two swells at least 2 s apart, each with `room_s` of track after
  it. A track with no swell is refused.
- **The mix is unchanged:** a swell lands on the cut where the music opens after the speech (as a
  strong bar does on a track with a beat), or plays at the first frame when nobody speaks; the
  same ducking, the same QA, the same retries. A mix the QA refuses passes to another track.
- **Its energy** counts no tempo point: its level alone decides.
- First run, on the owner's one such file (`monume-dramatic-dramatic-music`, emotional): taken,
  calm, 8 swells on its hits. Levelled on its average it failed the QA (it swings about 15 dB
  between hits: the open level read 6 dB under the floor, hits came through under speech).
- **Levelled on its swells** (the owner's decision, same day): for a track without a beat, the
  open gain, the duck under the voice and the QA's open level use the 90th percentile of its
  momentary levels (`bankmix.swell_db`), not an average the fades pull down. The QA's limits are
  unchanged. Local mixes of the monume track then pass: a silent video, and a spoken one after
  one deeper duck.

