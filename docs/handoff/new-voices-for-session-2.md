# "Try new voices", for Session 2 (2026-12-15)

Contract 0.21.0 (this PR; the API answers it in the next one) lets a spawner ask for a new set of
three voice samples, like "Try new looks". The first real spawn's voices all had the same accent, so the
person needs a way to hear others.

## What to build

- **A button on the pick screen, next to the voices**: "Try new voices" (or the wording you prefer).
  It calls `POST /spawn/genials/{spawn_id}/voices` (no body) and the answer is the spawn in status
  `creating`: poll it like after "Try new looks" until `looks_ready` (a minute or so: one call to the voice
  model).
- **Hide or disable it when `new_voices_left` is 0** (a new field of `Spawn`; a spawn starts with 2).
  Like `tries_max - tries_used` for looks (`PickLook.tsx`).
- **The looks are kept**; only `voices` change (new ids). The person's pick state for the voice must be
  cleared when the voices change. A look picked already can stay.
- **Errors**: `409 no_tries_left` (should not happen if the button follows `new_voices_left`),
  `409 spawn_not_ready` (not `looks_ready`), `409 spawn_expired`, `429` (the same limit as the other
  spawn actions).
- If the new voices cannot be made, the spawn goes back to `looks_ready` with the voices it had, and
  `new_voices_left` is still one less: the app needs nothing special, but a "the voices could not be
  changed" line is kind if the ids did not change.

Nothing in the cost shows to the person: it is paid from the spawn's own budget.
