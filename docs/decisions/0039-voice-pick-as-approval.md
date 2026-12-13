# 0039: A spawner's pick of a designed voice is its approval

- **Status:** Accepted (the owner's decision of 2026-12-12); amends [0020](0020-voice-approval.md)
- **Date:** 2026-12-13
- **Source:** the owner's answers on docs/plans/spawn-wiring.md; [0036](0036-eleven-v3-voices.md) says it was coming

## Context

ADR 0020 keeps the creation of a persona's voice (a paid fal job) behind `personas
approve-voice`, which the owner types at a terminal. A genial that a person spawns has no
owner at a terminal: its voice is one of three samples eleven-v3 designed (ADR 0036), and the
person who spawned it listens and picks one. The owner decided that this pick is the approval.

## Decision

- **For a spawned genial, picking a designed sample (`PUT /spawn/genials/{id}/choice`) is the
  approval** to create the provider's voice from that sample. It applies to **designed voices
  only**: audio that anyone uploads, or any clip that wasn't made by the design step of the spawn,
  never is, and has no way in (there is no upload in the spawn flow).
- **Where it lives.** The API writes one row of `platform.spawn_approvals` in the same transaction
  as the pick: the spawn, the user, the provider (`fal`) and the sample's sha256. The workers only
  **read and claim** it (`PostgresSpawnJobs`: `voice_approved`, `claim_voice_approval`); they have no way to write one. It is
  in `platform` and not in `agent.voice_approvals`, because the genial has no row in
  `agent.personas` until the import, and the API never writes the `agent` schema.
- **One approval pays for one job for that exact sample**, as in 0020: it is claimed when the job
  is sent, and used again only if that job failed without being billed. Another sample, a lost
  voice id or any other failure needs a new pick.
- **The genial gets the voice, not the approval.** When the owner approves the intro, the provider's
  voice id the spawn made (`platform.spawn_media_voices`) is copied to `agent.media_voices`, so the
  genial's posts narrate with it. No row of `agent.voice_approvals` is made: a voice lost later needs the
  owner's `approve-voice`, as for any genial.
- **House genials are unchanged**: `personas approve-voice`, typed by the owner at a terminal, with
  the handle, never from a script (0020). So is `spawn approve-voice` of the owner's own command-line
  spawns.
- **What the pick may cost is bounded**: the voice job's price (USD 0.007) is inside the spawn's cap
  and the room the pool keeps for it (docs/plans/spawn-wiring.md), and the spawn switch can stop it.

## Alternatives

- **The owner approves each spawned voice:** it would put a person at a terminal into every spawn.
- **No approval for designed voices:** the pick would be the only link between the person's choice
  and the money; keeping a row bound to the sample's digest keeps it auditable.

## Consequences

- `services/agents/CLAUDE.md`'s voice rule says "never give workers a way to approve": it now says
  that and that the spawner's pick of a designed sample, written by the API, is the one exception.
- ADR 0020 is amended by this one; its owner-only rule stands for every other voice.
