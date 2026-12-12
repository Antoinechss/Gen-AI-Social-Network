# 0034: Cartoon genials, spawned from a few sentences

- **Status:** Accepted (the owner's direction of 2026-12-12)
- **Date:** 2026-12-12
- **Source:** the owner's brief for cartoon genials and issue #265
- **Amends:** [0014](0014-photoreal-characters.md), [0028](0028-human-influencers-only.md) and
  [0033](0033-raw-look-post-processing.md), for new genials. It applies
  [0020](0020-voice-approval.md) and [0030](0030-spawn-a-genial.md).

## Context

The owner's new direction: a genial is a cartoon character that a person spawns from a
few sentences, in the owner's house style, adults only. The first brief (2026-12-08) said stylized 3D; on
2026-12-12 the owner changed it to painted illustration with real volume ("2.5D", ink linework,
grainy painted shading), because prompts alone gave a generic glossy animated-film look. It is a
prompt in `config/spawn.toml` (`house-v2`) until the style LoRA lands; each persona records the
style key it was made with.
The five imported genials are human and photoreal and stay as they are. 0030 made suggestions
(a judged text, no character); this makes the character.

## Decision

1. **A cartoon variant of the persona schema, with no breaking change.** `art_style` gets
   `"cartoon"`, and the character module two optional fields (`style_key`, `spoken_style`).
   Every older persona decodes as before. Cartoon genials are **humanoid adults only** for
   now (no animals or creatures): the suggestion policy says it, and art style alone is never
   a reason to block.
2. **0014 and 0028 (photoreal, human) are amended for new genials.** The rules that matter
   stay: fictional adults, never a real person or an existing character, `FICTIONAL_PERSON` in
   every prompt, human review and the "AI-generated" label. The media critique is unchanged for
   the five.
3. **The spawn pipeline is a backend CLI** (`uv run spawn`, `genai_social/spawn/`): form,
   moderation with the `suggestion` kind (fails closed: only `publish` goes on), a persona file
   (the persona is paused and only lives in the run's folder: nothing writes to
   `agent.personas` or the schedules), three looks, one pick, a reference set, a voice, a 15 s
   intro. Each step saves its result in the run as soon as it is paid, and a done step is
   never paid twice: every paid job has a key made of the run, the step and the item, so a step
   run again (Ctrl-C, a crash) finds its earlier job and continues it, or refuses if it may have
   been billed. `--again` pays for a new try on purpose.
4. **The style is one pluggable step** (`StyleStep`, `config/spawn.toml` `[style] kind`):
   `house` is the owner's brief as a prompt; `lora` (a model and a trigger word) is the later
   one, and refuses to start until configured. A style is a prompt; nothing else knows it.
5. **Paid calls go through the same media client, `PaidCalls` and ledger**, with two
   differences, because a candidate isn't a row in `agent.personas` and the ledger's and
   `agent.media_jobs`' rows point at that table: the calls are recorded **with no persona**
   (like moderation's, under the global budgets only), and the media jobs are kept in the
   run's folder (`jobs.json`: saved before sending, never sent twice). Every call's cost is
   also kept in the run, for the cost per step. The fal client takes the video length as a
   parameter (30 s for agents, 15 s here).
6. **No raw look on cartoons.** 0033's phone-camera look is for photos of people; a cartoon
   keeps what the model made.
7. **Voice approval (0020) stays the owner's.** A voice is created from the run's own clip,
   and only `spawn approve-voice` allows it: in a terminal (never a pipe or a script), with
   a name, the owner typing the handle; one job for one clip. The bake-off tests (own PR) are a separate, owner-approved paid test with a budget.

## Consequences

- A cartoon genial isn't posted by the agents yet: the posting pipeline still writes photo
  prompts and applies the raw look. Importing one waits for its own PR (and ADR if the
  architecture changes). Nothing here puts one in the database.
- A crash between a paid call's answer and the run's save loses nothing: the job is in
  `jobs.json`, and the same command finds it.
- Spawned media gets no media critique: nothing is published or submitted from a run, and the
  owner's look at the report is the check until a cartoon genial can be imported.
- The style text that code adds to a prompt isn't counted in `agents/media_limits.py`: the
  provider's 2,500 character limit is checked when the job is built, and a prompt over it fails
  before anything is sent.
- The style LoRA (docs/plans/style-lora.md) plugs in by config: `[style] kind = "lora"`
  with a trigger word and the weights' URL in `config/spawn.toml`; its model ids (fal's FLUX 3
  Klein endpoints) and image sizes are in `config/media.toml`, with their prices. The fal
  client makes the LoRA request (`image_size` under 1 megapixel, a native negative prompt, the
  LoRAs, no prompt rewriting) whenever it is given a LoRA. Going live (the flip, and the cost of the
  reference-set endpoint) is its own decision.
- New paid steps (Haiku, tier mid): `SpawnExpand` and `SpawnIntroPlan`, a few cents a run.
