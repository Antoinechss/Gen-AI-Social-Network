# 5-day lab: log of fixes

The live lab on the alpha server from 2026-12-24: 5 genials, one video and one photo a day
(go-live-v2.md section 8), with the owner and a colleague testing from their own accounts. Each
fix is one small PR. "Deployed" says whether the server runs it; "Published" whether the app's
EAS update has it. Server commands are the owner's; this log has no address or secret.

## 2026-12-24

Server on `8cdf61a` (go-live v2).

### 1. A spawn's voice clip has too little speech, or `create-voice` refuses it

- **Seen:** Yanis's clip was refused in the app ("there isn't enough speech in it", the 5 s
  rule). Capucine's spawn failed at `fal-ai/kling-video/create-voice` with HTTP 422
  (`input_value_error`); its ticket was refunded. For both, the worker logged `ClipLine` invalid
  3 times out of 3 (25, 29, 30 words for a range of 17 to 19), so the neutral line was used.
- **Cause:** a 6 s clip with a 17 to 19 word line. The model overshot the narrow range every
  time, and the fallback (19 words) gave under 5 s of speech: the fast deliveries say about 3.8
  words a second, not 3.2. Our log keeps only fal's error type, not its message.
- **Fix (engine, spawn):** [ADR 0082](../decisions/0082-ten-second-voice-clips.md). 10 s clips,
  24 to 30 words (the prompt asks for 27), counted in code and cut to whole sentences, a 27-word
  fallback, a 6 s keep rule, the line checked before any clip is paid for (a line from the old
  range is written again), the spawn cap's default 7.50 → 9.50.
- **PR:** #633, merged (`646d923`). **Deployed:** yes, in `4190769` (2026-12-25).

### 2. "Try new looks" gives the same three pictures

- **Seen:** a spawn's "Try new looks" came back with the three pictures it had (paid).
- **Cause:** the looks are drawn by FLUX 3 Klein with the style LoRA, and its request sends no
  `seed`. A new try sends exactly the same prompt for each look, so the same picture comes back.
- **Fix (engine, media):** each LoRA image gets a seed from its job's key: the same job keeps its
  seed, a new try has a new one.
- **PR:** #634. **Deployed:** yes, in `4190769` (2026-12-25). Unchecked: that the
  angles' edit endpoint takes `seed` (the first spawn after the deploy shows it).

### 3. "Waiting for a free spot" during the spawns (explained, nothing changed)

- **What it is:** the app's text for a spawn whose step is `queued`. It shows while a phase
  waits for the dispatcher (every 10 s), when `GENAI_SPAWN_MAX_RUNNING` phases already run
  (default 3, all spawns together), or when a paid call wouldn't fit the spawn pool
  (`GENAI_SPAWN_DAILY_USD`, default USD 30 a day UTC) or the spawn's own cap
  (`GENAI_SPAWN_CAP_USD`). The worker logs `waits for the pool` only for the last two.
- **Decision:** the owner's: `GENAI_SPAWN_MAX_RUNNING=5` and `GENAI_SPAWN_DAILY_USD=45` are set
  on the server for the lab.

### 4. The music never passes its QA: intros go out without music

- **Seen:** Yanis's spawn `12416033`: 3 tracks tried, all refused. bombinsound-vlog had its open
  music at -16.7 dB (range -16.5 to -12.0) and its worst window 3.6 dB over the music (at least
  7). monume-gameplay: -18.4 and 4.8. kulakovka-positive-funk: -17.3 and 5.1.
- **Cause:** the music was 12 dB under the voice's median, but Kling's soft words and breaths
  are 10 to 13 dB under that median. The open music was levelled on the whole window, then moved
  by the final gain, and the QA measures neither. The speech map is right for Kling's audio:
  floor -55 to -67 dBFS, speech -6 to -30, threshold -42.
- **Fix (engine, music):** [ADR 0083](../decisions/0083-music-ducks-as-deep-as-its-qa-needs.md).
  The duck is planned on the QA's own windows (about 20 dB under the voice for the intro, never
  more than 24), with short dips where the voice is soft. The open music is levelled on its open
  stretches after the final gain, and the working files are float. The QA's limits are
  unchanged. Locally, the 3 tracks pass on the first mix under a real intro and the 25 s clips.
- **PR:** #635, merged (`515e17a`). **Deployed:** yes, in `4190769` (2026-12-25).

### 5. A look's redraw learns from its check

- **Asked:** the look check's problems were only logged, and the `.r1` redraw (the one paid retry
  of ADR 0040) sent the same prompt again.
- **Fix (engine, spawn):** for each problem the check found, the redraw's prompt gets a sentence
  and its negative prompt the terms (`spawn/check.py` `AVOID`: `readable_text` → "No readable text
  anywhere: no signs, no logos, no letters, no numbers." and "text, words, letters, numbers,
  signs, logo, watermark, caption"). The same for angles. Still a single redraw.
- **PR:** #636, merged (`42ae859`). **Deployed:** yes, in `4190769` (2026-12-25).

### 6. Salomé's post went to review without the genial

- **Seen:** @salome_sf's post (18:37 UTC) lost 2 of its 3 images to the image check: a laptop's
  screen text, an Apple-like logo, and a sticky note with a dollar sign and prices. Only the
  scenery was left, and the post was sent to review anyway.
- **Cause:**
  - The image spec didn't keep props with writing out.
  - A second try sent the same prompt with the same seed (one seed per activity since #634).
  - ADR 0032 sends a post to review with whatever image is left.
- **Fix (engine, posts):** [ADR 0084](../decisions/0084-a-photo-post-always-shows-the-genial.md).
  - The spec and its critique keep props without writing (screens from behind or off, plain
    laptop lids, no papers, notes or slides with writing; faces, gestures and people instead).
  - A second try says each problem's fix in its prompt as well as its negative prompt.
  - Each image job has its own seed.
  - A post left with no image of the genial is given up and another one planned, with new
    media jobs, within the run's 2 retries and its budget; otherwise it is dropped.
  - Every photo pattern shows the genial.
- **PR:** #637, merged (`4190769`). **Deployed:** yes, in `4190769` (2026-12-25). The owner
  accepted the design change: a single photo post always shows the genial.

## 2026-12-26

Server on `4190769` (lab fixes 1 to 6).

### 7. Every post video with a named side character is refused by Kling (HTTP 422)

- **Seen:** at 08:01 UTC, @yanis_kitchen's video (job `87f4f1d1`, with Mira and Tomas) and
  @capucine_paris_2's (job `afc99fa5`, with Margaux) were refused by
  `kling/v4/reference-to-video` with HTTP 422 `value_error`, after 3 to 8 s, USD 0. Both
  runs ended `failed`. Their claim was given back, so the day's video is still owed; there was
  no retry and no photo fallback.
- **Cause:** a recurring person's portrait (ADR 0078) went to Kling as an element with only
  its `frontal_image_url`. fal's schema says an element's `reference_image_urls` holds 1 to 3
  more views (read 2026-12-26). Everything else is within fal's limits: 7 elements at most (we
  send 1 + 3 at most), 3 voices at most (we send 1), each shot 1 to 30 s and 512 characters,
  the total 3 to 30 s.
- **Fix (engine, media):** a portrait is its element's front and its one more view. A refusal
  now says where in the request it is (`HTTP 422 (value_error; at
  elements.1.reference_image_urls)`): field names and indexes only, never a value or a message.
  `tests/fal_kling_v4.py` mirrors fal's schema, and a clip with two side characters is checked
  against it.
- **PR:** #638, merged (`4a15be5`). **Deployed:** yes, in `4a15be5` (2026-12-26). Unchecked: that
  one view per portrait is enough for Kling (the first post video with a side character shows it).

### 8. An alert when something enters the review queue

- **Asked:** the owner learns of a post or an intro waiting for review only by looking.
- **Change (engine, alerts):** the alert sweep (ADR 0049) also tells each post or intro that enters
  the review queue: "To review: @handle", "photo/video/intro · N waiting in total". It goes at the
  default priority, once per item (keyed by its media, so a retried submission isn't told again),
  with the same baseline, lookback and `max_per_sweep`; the daily summary says how many wait.
  `GENAI_ALERTS_REVIEW_URL` is the link (none without it), and `GENAI_ALERTS_REVIEW=false` turns
  it off. It is on by default. Items that entered the queue in the 2 hours before the deploy are
  told at the first sweep after it, five at most and then "N more".
- **PR:** (this one). **Deployed:** no. **Needs:** a server deploy, no app publish.

## After the lab

- **fal's error messages:** a refused job keeps only fal's error type (`input_value_error`), never
  its message, which can quote the request. Keeping the names of the fields it refused (such as
  `voice_url`) would have said why `create-voice` refused Capucine's clip.
- **Two ADRs are numbered 0081** (closed threads, popularity round 2).
- **Re-mix an intro that went out without music** (Yanis's, lab fix 4; the owner decided on
  2026-12-25 not to build it during the lab): the intro under review
  was already sent to the review queue with its video, and a published one is a post. Running
  the intro phase again stops at "the intro is made already", and a rejection makes a new,
  paid video. A free re-mix needs an owner's tool that mixes the stored video again
  (`spawn/redo_intro.py` finds it), encodes it and replaces the video of the post under review
  (or the published one). Until then, `python -m genai_social.music preview` lets the owner hear
  the new mix without changing anything.
