# 0020: Creating a persona's voice needs the owner's approval

- **Status:** Proposed. Amended by [0039](0039-voice-pick-as-approval.md): for a spawned genial, the spawner's pick of a designed voice is the approval.
- **Date:** 2026-12-01
- **Source:** the owner's request, issue #49

## Context
Creating a voice on fal is a paid call. It happened on its own with a persona's first
narrated video ([0012](0012-kling-through-fal.md)). The owner wants to approve each one.

## Decision
- **Only an admin command approves:** `personas approve-voice <handle> --by NAME`, which a
  person confirms in a terminal by typing the handle. There's no flag to skip that, and the
  worker's code can't add approvals.
- **Stored as a log** (`agent.voice_approvals`): persona, provider, the clip's checksum,
  who approved, when, and the job that used it.
- **One approval pays for one job for that exact clip.** It's claimed as the job is sent. It
  can only be used again if that job failed without being billed and can be retried. A new
  clip, a lost voice id or any other failure needs a new approval.
- **Without it, no voice is created.** The persona's videos are made without narration, and
  a narrated spec is refused before anything is reserved.

## Alternatives
- **A button in the admin tool:** it would work too. A command was less to build, and needs
  a person at a terminal.
- **A setting listing approved personas:** no date, approver or single use.

## Consequences
- Before switching to fal, each persona to be narrated needs an approval, after
  `personas sync`.
- The terminal check stops scripts and scheduled jobs, not someone who controls a terminal
  or the database.
- An unused approval can't be withdrawn without changing the database.
