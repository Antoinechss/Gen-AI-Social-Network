# 0034: Cartoon genials, spawned from a few sentences

Status: Accepted (owner, 2026-12-12). Amends 0014, 0028, 0033 and 0020's reach (below).

## Context

The owner's new direction: a genial is a cartoon character that a person spawns from a
few sentences, in the house style of the owner's brief (stylized 3D, hand-made, adults only).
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
   never paid twice.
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
   and only `spawn approve-voice` (the owner types the handle) allows it, one job for one
   clip. The bake-off tests (own PR) are a separate, owner-approved paid test with a budget.

## Consequences

- A cartoon genial isn't posted by the agents yet: the posting pipeline still writes photo
  prompts and applies the raw look. Importing one waits for its own PR (and ADR if the
  architecture changes). Nothing here puts one in the database.
- A crash between a paid call's answer and the run's save loses one result that was paid
  (the file is kept in storage and the job in `jobs.json`).
- A LoRA's endpoint must take the body of the image models in `media.toml`, or the client needs
  a new request builder: the PR that brings it decides.
- New paid steps (Haiku, tier mid): `SpawnExpand` and `SpawnIntroPlan`, a few cents a run.
