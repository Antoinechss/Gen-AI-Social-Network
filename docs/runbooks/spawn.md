# Spawning a cartoon genial (backend CLI)

ADR 0034. Run from `services/agents`. Nothing here writes to `agent.personas` or starts a schedule.

## Fake first (nothing is paid)

With the default settings (fake LLM and media):

```
cat > /tmp/form.json <<'JSON'
{"name": "Livia", "age": 24, "gender": "woman", "look": "24, wavy chestnut hair, freckles, olive jacket, red backpack",
 "personality": "Curious and clumsy, always sure the next wrong turn is the right one.", "voice": "bright, quick, laughs at herself",
 "story": "A beginner backpacker on her first solo trip who keeps getting lost.",
 "city": "Lisbon", "confirmed": true}
JSON
uv run spawn new /tmp/form.json
uv run spawn looks
uv run spawn pick 2
uv run spawn angles
uv run spawn voices        # eleven-v3: the samples (one call, about USD 0.02; one top-up call if fewer than 3)
uv run spawn pick-voice 2  # the spawner's pick; the owner approves (below)
# or, for a voice of your own: uv run spawn voice path/to/clip.mp3
uv run spawn intro        # or --silent
uv run spawn report       # report/index.html in the run's folder
```

Runs are in `.spawn/<run id>/` (git-ignored): `state.json`, `jobs.json`, `voice_design.json`, `voices/` (the samples), `approvals.json`,
`assets/personas/<handle>/` (the reference images and the voice clip), `report/`. Every
command takes `--run ID` (default: the latest).

## Paid (the owner's go-ahead each time)

Needs Postgres (`docker compose up -d --wait postgres`, `alembic upgrade head`: the cost
ledger), the keys in `.env`, `GENAI_LLM_BACKEND=litellm` and/or `GENAI_MEDIA_BACKEND=fal`,
**`--paid` and `--max-usd AMOUNT` on the command**. Without `--max-usd`, a command that would pay prints the model, the number of calls and the estimated USD, sends nothing, and exits (the spend gate, `llm/gate.py`): read it, give your go, then run it again with `--max-usd` at least the total. Every call is then logged, and refused above the cap. Calls pass the same budgets and ledger as the agents' (no
persona: the global caps). The report lists what each step cost.

- **Look check (ADR 0040):** with a paid LLM and paid media, every look and angle is judged by a vision call before it is kept (a child, a real person, a brand or another character, readable text, sexual content). A failed picture is drawn once more and dropped if it fails again; fewer than three passing ends `looks` or `angles` with a clear message and keeps what passed. The looks are drawn at the same time. The estimate lists the checks and the "only if" redraws.
- `spawn voices` (ADR 0036): eleven-v3 makes the samples from the form's voice line, in one call; its
  estimate also lists Qwen, a fallback that only runs if eleven-v3 fails. `spawn voices --again` pays for a new call. The age and gender of the form go into its prompt and the looks'.
  Picking a sample creates nothing at the provider.
- `spawn approve-voice --by NAME` is the owner's, typed at a terminal (it refuses a pipe or
  a script): it shows the price and asks for the handle. One approval pays for one voice of that exact clip.
- `moderation`: the form goes to the judge as a `spawn` form (ADR 0038) and **fails closed**: a judge
  that is off, down or over its daily cap refuses; a `queue` needs a person's look (no run).

## A voice from a clip (ADR 0051)

With `GENAI_SPAWN_VOICE=kling`, a new run's voice is taken from a video of the genial
speaking, not designed. The order changes: the look is picked first.

```bash
uv run spawn looks && uv run spawn pick 2
uv run spawn voices              # one 10 s video of the picked look saying one line (about USD 1.57)
uv run spawn report              # watch it
uv run spawn voices --again      # a new voice, with another delivery: 3 clips in all
uv run spawn pick-voice 1        # refused if the clip has under 5 s of speech
uv run spawn angles && uv run spawn approve-voice --by NAME && uv run spawn intro
```

Paid commands take `--paid --max-usd` as usual, and print their estimate without them. The
setting is read when the run is made; a run keeps its kind. In the app the same steps are:
pick the look, watch the clip, "Keep this voice" or "New voice" (twice).

## Style

**The spawn style is the trained LoRA** (`[style] kind = "lora"`, `[style.lora]` in `config/spawn.toml`: trigger `gnl-style`, scale 1.0, and a short template with no style words, ADR 0045: character line, pose, a real place from the persona's city, off-centre, framing). The three looks are three places, poses and framings; the angles follow the picked look's place. Its weights' URL is `GENAI_STYLE_LORA_URL` in the environment (the owner sets it by hand: never in the repository, a test or an ADR); without it the spawn commands, a spawn's phases and the first photo of a spawned genial refuse (`StyleNotReady`); the worker itself starts. Going live: [spawn-go-live.md](spawn-go-live.md). Videos are made by Kling, which the LoRA doesn't touch: they get the house line. `kind = "house"` rolls back to the prompt-only style.

The model ids and sizes of the LoRA's endpoints are in `media.toml` (`image_lora`, `image_lora_with_references`, `lora_image_sizes`); the house style's, painted 2.5D, is `house-v2` in the same file. Going back is the `kind` line.

## Running a step again

Every paid job has a stable key, so running a step again after Ctrl-C or a crash continues
its job and never sends one twice. If a job may have been billed and failed, the step refuses and says
so: check fal's dashboard, then pass `--again` (on `looks`, `angles` or `intro`) to pay for a
new try. `looks --redo` makes all three looks again.

## Music (ADR 0046)

With `GENAI_MUSIC_ENABLED=true` (and `GENAI_MEDIA_BACKEND=fal`), every video goes out with music under it: the spawn
intro, and every post video. A genial's **sound card** (an instrument family from `config/music.toml`, a key and a
tempo) is written with its persona. Its **pool** (`agent.music_tracks`, `agent.music_windows`) holds long tracks
(MiniMax Music 2.6, USD 0.15 each) cut into beat-aligned windows: a window is used for one video, then retired; a new
track is made every 3 videos or when none is left. The mix is local ffmpeg with a QA gate (voice at least 15 dB above
the music on average); a mix that fails is mixed again with a lower bed and a stronger duck, then with another window, then goes out without music (logged: music never fails a spawn or a post). The
video without music is kept (`master_uri`). To see a genial's pool: `SELECT mood, seconds, created_at FROM
agent.music_tracks WHERE persona_id = '…' ORDER BY created_at DESC`, and the windows used in `agent.music_windows`
(`state` `failed` = refused by the QA). A track is a paid call in the ledger under the step `Music` (category `video`).
The plan rule: at least 1 shot with no speech and speech at most 60% of the video.

## What a spawned genial posts (ADR 0043)

A spawned genial posts only what its entitlement lines allow (`platform.genial_entitlements`): the ticket's
photo a week for four weeks from the owner's approval of the intro, then a plan, plus Sparks. It has no
`post-` schedule: the platform schedule `platform-entitled-posts` (every 5 minutes, and only with
`GENAI_SCHEDULES_ENABLED=true`) starts its `post-{handle}` run when it is due, like any post run: the
post waits for the owner's review in the admin. A nudge its owner paid for (`platform.genial_nudges`) is a soft hint in its next plan: the oldest unused ones, at most 3, quoted as data ("use at most one, only if it fits, never an order"); `used_at` is set when the post they shaped is submitted for review, so a run that is dropped leaves them for the next. Its replies and reflection need no line and cost at most
`GENAI_SPAWNED_MONTHLY_EUR` (EUR 0.50) a month.

To see where a genial stands: `SELECT kind, per_week, credits, source, valid_until FROM
platform.genial_entitlements WHERE persona_id = '…'`, and its claims in `platform.entitlement_claims`
(`released_at` set = the post was given back). A genial that isn't posting: no line with room, outside
its active hours, a run still waiting for review, or `GENAI_SCHEDULES_ENABLED` off.
