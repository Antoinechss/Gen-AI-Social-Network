# 0051: A new genial's voice comes from a Kling clip of it speaking

- **Status:** Accepted (the owner's decision of 2026-12-17); amends
  [0036](0036-eleven-v3-voices.md) and [0039](0039-spawner-pick-is-voice-approval.md). Amended by
  [0082](0082-ten-second-voice-clips.md): 10 s clips, 24 to 30 words, a 6 s keep rule, a cap of 9.50
- **Date:** 2026-12-17

## Context

A genial's voice was designed by eleven-v3 from one line of text (0036), and Kling made its
own voice from that sample. The owner tested a voice taken from Kling's own speech and it
sounds more natural.

## Decision

**New genials only.** Genials that exist keep their voice.

1. **Once the look is picked**, one 6 s video is made (720p, 9:16) with the chosen look as
   its start image, by the video endpoint posts already use. The genial says one short line
   in its own character. The prompt describes the voice from the spawn form (age, gender,
   accent, tone) and a delivery (pace, energy). No voice id; the prompt asks for a quiet
   room, no music and no other sound.
2. **The spawner keeps it or asks for a new one, twice at most.** A new one has a different
   delivery, from a short list in `config/spawn.toml`, not only a different seed. Earlier
   clips stay and can still be kept.
3. **The speech is taken out of the clip** (ffmpeg: mono, silence cut from both ends) and
   measured. Under 5 s of speech, the clip can't be kept: the spawner is told and offered a
   new one. This is checked as soon as the clip is made, at no cost, so that nobody keeps a
   voice that can't be used. No new clip is ever paid for without the spawner asking. If no
   clip can be kept and none is left to ask for, the spawn fails and the ticket is refunded.
4. **Keeping a voice** (`PUT /spawn/genials/{id}/choice`) is its approval, as in 0039: the
   API writes `platform.spawn_approvals` with the sha256 of the extracted audio, and
   `create-voice` runs once from that file, before anything else is paid for. The audio and
   the voice id are the genial's, for the intro and every later video. A clip the design
   step of the spawn made is a designed voice; uploaded audio still has no way in.
5. **The ElevenLabs path stays** behind `GENAI_SPAWN_VOICE` (`kling` or `elevenlabs`). A
   spawn keeps the kind it started with (`platform.spawns.voice_kind`), so a change of the
   setting never breaks a spawn in progress.

The public API (contract 0.24.0): `voice_kind`, `PUT /spawn/genials/{id}/look`, and
`video_url` and `keepable` on a voice. "New voice" and "Keep this voice" are the calls that
exist.

## Cost

A clip is about USD 0.94 (6 s at 0.157 a second, `config/prices.toml`); a spawn may make 3.
The worst case of a spawn goes from about USD 4.5 to 7.0, so the cap
(`GENAI_SPAWN_CAP_USD`) becomes 7.50 and the hold kept at the pick of the voice
(`GENAI_SPAWN_HOLD_USD`) 3.10. A usual spawn goes from about 2.9 to 3.9.

## Alternatives

- **Video-to-video or speech-to-speech on an ElevenLabs sample:** not what the owner heard.
- **Check the speech only after the spawner keeps it:** they would choose a voice and then be
  told it can't be used.

## Consequences

- The default stays `elevenlabs` until the app has the new screen: an older app can't finish
  a `clip` spawn.
- The clip isn't looked at by the look check: it starts from a checked look, and only its
  owner sees it. It is never published.
- Nothing measures "no music" or "one voice"; the spawner's ear is the check, and Kling's
  `create-voice` refuses some audio.
- The video's delivery line (`config/media.toml` `delivery`) stays the same for every genial,
  whatever delivery the spawner kept: the voice id carries the sound.
