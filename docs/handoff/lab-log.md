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
- **PR:** #633, merged (`646d923`). **Deployed:** no. **Needs:** a server deploy, no app publish.

### 2. "Try new looks" gives the same three pictures

- **Seen:** a spawn's "Try new looks" came back with the three pictures it had (paid).
- **Cause:** the looks are drawn by FLUX 3 Klein with the style LoRA, and its request sends no
  `seed`. A new try sends exactly the same prompt for each look, so the same picture comes back.
- **Fix (engine, media):** each LoRA image gets a seed from its job's key: the same job keeps its
  seed, a new try has a new one.
- **PR:** #634. **Deployed:** no. **Needs:** a server deploy, no app publish. Unchecked: that the
  angles' edit endpoint takes `seed` (the first spawn after the deploy shows it).

### 3. "Waiting for a free spot" during the spawns (explained, nothing changed)

- **What it is:** the app's text for a spawn whose step is `queued`. It shows while a phase
  waits for the dispatcher (every 10 s), when `GENAI_SPAWN_MAX_RUNNING` phases already run
  (default 3, all spawns together), or when a paid call wouldn't fit the spawn pool
  (`GENAI_SPAWN_DAILY_USD`, default USD 30 a day UTC) or the spawn's own cap
  (`GENAI_SPAWN_CAP_USD`). The worker logs `waits for the pool` only for the last two.
- **Decision:** the owner's.

### 5. A look's redraw learns from its check

- **Asked:** the look check's problems were only logged, and the `.r1` redraw (the one paid retry
  of ADR 0040) sent the same prompt again.
- **Fix (engine, spawn):** for each problem the check found, the redraw's prompt gets a sentence
  and its negative prompt the terms (`spawn/check.py` `AVOID`: `readable_text` → "No readable text
  anywhere: no signs, no logos, no letters, no numbers." and "text, words, letters, numbers,
  signs, logo, watermark, caption"). The same for angles. Still a single redraw.
- **PR:** (this one). **Deployed:** no. **Needs:** a server deploy, no app publish.

## After the lab

- **fal's error messages:** a refused job keeps only fal's error type (`input_value_error`), never
  its message, which can quote the request. Keeping the names of the fields it refused (such as
  `voice_url`) would have said why `create-voice` refused Capucine's clip.
- **Two ADRs are numbered 0081** (closed threads, popularity round 2).
