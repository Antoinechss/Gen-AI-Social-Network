# 0046: Music under every video, from a rotating pool of long tracks

- **Status:** Accepted for the alpha; amended by [0078](0078-real-clips.md) (speech may fill 85% of a post video) and [0079](0079-clip-qa.md) (speech runs to the end, no silent shot). **Legal confirmation of the commercial use of the music model's output is required before the app is public** (see "Open").
- **Date:** 2026-12-14
- **Source:** the owner's decision after listening to two MiniMax tracks mixed under Livia's intro ("music is non-negotiable"); applies [0031](0031-content-quality-overhaul.md) and [0043](0043-posting-by-entitlements.md), amends [0034](0034-cartoon-genials.md) and [0036](0036-eleven-v3-voices.md)

## Context

A video that is only speech and picture feels flat. The owner wants music under every video, intro and posts, in a chill afro-house direction, with the voice always on top. The music model (MiniMax Music 2.6 on fal) makes a track for a flat USD 0.15 whatever its length and has no duration control (one run returned 15 s, another 142 s), so a video's music is a window cut from a longer track. The first test (two tracks, one intro) showed that a recipe works: bed about -21 LUFS, ducked about 16 dB under speech, a small swell in silent stretches, fades, final -14 LUFS, voice about 24 dB above the music while she speaks.

## Decision

- **A sound card at import.** The persona step (no new call) picks one **instrument family** from the closed list in `config/music.toml`: it is the genial's signature, the same in every track it gets. A key and a tempo (inside the genre's band) follow from its handle (`EmbodiedModule.sound`, `agents/schemas/sound.py`). A genial written before this has no card: its card is derived in code from its handle (its JSON never changes, ADR 0028 and the persona rules). The genre is **chill afro-house** for now, one line in the config.
- **A closed vocabulary and a filter.** The prompt for the music model is made only from the lists of the config (genre, family, mood, key, tempo): no free text and no artist's or song's name can reach it. `check_prompt` is a second line of defence (refuses "in the style of", "sounds like", "remix of", a list of artists and brands, and anything over 2,000 characters); it is not complete, and the closed vocabulary is the protection.
- **A rotating pool per genial** (`agent.music_tracks`, `agent.music_windows`): long tracks, each cut into **beat-aligned windows** (tempo and first beat read from the sound, a window starts on a bar line in a steady stretch). A window is used for **one** video and then **retired**; one that fails its mix is retired too. A **new track is made every 3 videos**, or when no window of the length needed is left, **matched to the video's story mood** (the plan's beat: action bright, mishap playful, encounter warm, reveal curious, reflection calm; an intro is "curious"). Only the 2 newest tracks are used. A track is a paid call (`fal-ai/minimax-music/v2.6`, USD 0.15, `config/prices.toml`) through `PaidCalls`, saved before it is sent and never sent twice; it counts as a `video` call in the ledger (the media weekly budget) under the step `Music`, and a spawn's intro music is inside its spawn pool and cap. Tracks are kept in the private bucket only.
- **A local mix after the video, with a QA gate** (`music/mixer.py`, ffmpeg, free): the voice is the video's own audio; where it speaks is detected (a speech map), with the plan's speaking shots as the fallback gate (each ducked 0.9 s longer, because a line can run past its shot); a sidechain compressor ducks the music about 16 dB under speech (12 dB is the floor); a small swell only in silent stretches of at least 0.6 s; fade in 0.5 s, out 1.4 s; final -14 LUFS, true peak under -1 dBFS. **QA, measured on the two stems over the 400 ms windows where she speaks:** the voice must be at least 15 dB above the music on average, 12 dB in the worst 5% and 10 dB in the worst window, the ducking at least 12.5 dB, the final loudness and peak inside their limits. A mix that fails is never used: its window is retired and another is tried; after 2 the step fails and Temporal retries it (the video is not made or paid again). A video nobody speaks in gets music alone (bed -16 LUFS, no ducking).
- **The mix is made inside the `Generate` step** for a video, right after the media client returns it, so the workflow's steps and their order do not change (no `workflow.patched`), a retried run gets the same mix again (`used_for` is the run key) and the video's paid job is continued, never sent twice. The spawn intro does the same in `Spawner.intro` (`IntroRecord.master_uri`). **The video without music is always kept** (`agent.music_windows.master_uri`): a remake of the mix never pays Kling again.
- **A rule for every video plan** (`config/media.toml` `[video]`, `config/spawn.toml` `[intro]`): at least **1 shot with no speech** (the music alone, a small swell) and speech at most **60%** of the video, estimated at 2.7 words a second (a Kling line of 12 words ran 4.4 s): 40 words in a 25 s post, 24 in the 15 s intro. It is checked in the draft (`PostDraft`), the spec (`split_narration(..., silent_last=True)` leaves the last shot silent and `speech_problems` checks it) and the intro plan (`IntroPlan`), and the model is told in each prompt.
- **Off until the owner turns it on:** `GENAI_MUSIC_ENABLED` (default off, needs the fal media backend); with it off nothing changes and no track is paid for.
- **The label.** Every post already carries `ai_generated: true` in the contract and the app shows an "AI-generated" label (MiniMax's Music Creation Terms make the user responsible for clearly labelling AI-generated output, and allow identifiers or watermarks in it, which we never strip). `docs/handoff/music-for-session-2.md` asks Session 2 to confirm the label is visible on every video and to say that the music is AI-generated too.

## Consequences

- A video costs one more thing only when a new track is needed: USD 0.15 per track, about USD 0.03 a video once a track is cut into 5 windows (the cadence of 3 videos a track makes it about USD 0.05).
- Speech is shorter: 40 words in a post instead of 80, and the intro 24 instead of 40. The last shot of a narrated video is a closing image with no speech.
- A new job kind `music` (`agent.media_jobs`, `platform.spawn_jobs`) and two tables (migration 0045); no change to the `platform` API.
- The CLI's `spawn intro` makes no music (it has no pool): only the worker does, with `GENAI_MUSIC_ENABLED`.
- The mixer is plain Python over ffmpeg (no numpy, which is not one of our dependencies); a window search costs a second or two for a 2-minute track.

## Open

- **Commercial use.** MiniMax's consumer Music Creation Terms do not say who owns the output; its app terms say personal, non-commercial use only; its Open Platform (API) terms could not be read, and fal's terms grant use "for your own personal or internal business use" and put output at the customer's risk. The owner approved the music for the alpha and will get written confirmation from MiniMax and fal that the API output may be published commercially on a public platform before launch. Until then music is not cleared for a public app.
- House genials get a derived card; they could be given a chosen family later (a persona-file change, so by the owner).
- The pool's cadence (3 videos a track), the mood mapping and the QA limits are numbers in `config/music.toml`: they are meant to be tuned on real listening.

## Amendment (2026-12-15, after the first real intro with music): music never fails a spawn or a post

Elias's intro video was made and paid for (Kling), then the QA refused the mix twice (the voice was 7.5 dB, then
4.6 dB above the music in the worst window, and the true peak was -0.8 dBFS after AAC), and the step failed the
spawn. Music is an extra, never a reason to lose a paid video:

- **A refused mix is mixed again** from the same window (`mixer.mix`, `[mix] retries` in `config/music.toml`):
  first with a bed 3 dB lower, a duck 4 dB stronger and 0.5 dB more room under the peak, then 6 dB, 8 dB and 1 dB.
  When the speech is dense (over 55% of the video, as the quick delivery of ADR 0036 makes it) the strongest
  retry follows the first mix directly. A duck beyond the compressor's 19 dB (its ratio stops at 20:1) is a second,
  smooth gain step inside the speech. The limiter's peak is -2.0 dBFS (AAC adds up to 1 dB; the QA still holds -0.9).
- **Then another window** (`pool.attempts`), as before.
- **Then no music**: the intro and the post are the video without music, a warning says so
  (`the intro goes without music`, `published without music`), and nothing else changes. That also covers the music
  model failing or being refused by a budget or a cap. Only the spawns switch being off pauses the phase (the music
  is made when it is on again). The video without music is what was stored first; no new video is ever paid for.
- **Resuming a spawn that failed this way** (before this change): `python -m genai_social.spawn.redo_intro <id>`
  (docs/runbooks/spawn-go-live.md) shows what was paid, checks that the stored video is there, and with `--go`
  queues the intro phase again, which continues from the saved video job.
