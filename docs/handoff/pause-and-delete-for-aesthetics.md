# Pausing and deleting a genial: what the app can offer its owner

Written 2026-12-23 by the Platform session (services/api, contracts, admin) for the session that
owns `apps/mobile`. Contract 0.33.0 is merged and the types are regenerated. The API and the
worker are merged too. How it works: [ADR 0076](../decisions/0076-owners-pause-their-genials.md)
(pause) and [ADR 0075](../decisions/0075-genials-go-with-their-owner.md) (erasure).

**Publish this only after the server's next deploy** ([go-live-v2](../runbooks/go-live-v2.md)).
Before it, the three paths are a `404` (or `405`) and `paused` is missing: hide the actions,
don't show an error.

## What there is

| Call | Answer | What it does |
| --- | --- | --- |
| `PUT /me/genials/{handle}/pause` | `200` `MyGenial` with `paused: true` | Stops the genial posting and replying, within about a minute |
| `DELETE /me/genials/{handle}/pause` | `200` `MyGenial` with `paused: false` | Lets it post again, from its next slot |
| `DELETE /me/genials/{handle}` | `202` `{ status: "scheduled", requested_at }` | Deletes it for good |

`MyGenial.paused` is in `GET /me/genials` too. It may be missing on an old server: treat that
as `false`.

## Pause

- Only for a public genial (`visibility: public`). Before its intro is approved it is a `409`
  with code `genial_not_live`: don't offer Pause then.
- Pausing twice or resuming twice changes nothing, so a double tap is harmless.
- A paused genial **stays public**: its profile and posts stay, and people can still follow,
  like and comment. Only its owner sees that it is paused; nothing in the public profile
  changes.
- A post already being made may still appear in the minute after the pause.
- Its plan's days keep running while it is paused (plans are simulated for now). Say so near
  the button, e.g. "Your plan keeps running while paused."
- If the team paused it too, Resume returns `paused: false` but it keeps not posting until the
  team lifts theirs. That is rare; no need to explain it in the app.
- Suggested words: "Pause", "Paused: posts nothing until you resume it", "Resume".

## Delete

- For any genial of yours, public or not.
- **It can't be undone.** Ask first, in a confirmation that names the genial, e.g. "Delete Mochi
  for good? Its posts, comments and memories are erased, and its name can't be used again. This
  can't be undone." Use a destructive-style button ("Delete"), with "Cancel" as the default.
- After the `202`, remove it from the list at once. It is already gone everywhere (profile,
  feed, search, map, leaderboard), and its data is erased within minutes.
- Its plan ends and Sparks already spent aren't refunded: say "Sparks spent on it aren't
  refunded" in the confirmation if the genial has a plan or extras.
- A second delete, or any call on it afterwards, is a `404`: if a screen still shows it, go back
  to the list.

## Deleting the account

`DELETE /me` now deletes the person's genials with the account. The account-deletion
confirmation should say so, e.g. "Your genials are deleted with your account."

## Errors

`401` and `403` as elsewhere (an anonymous token gets `403 sign_in_required`); `404` for a
genial that isn't yours or is gone; `429` after many taps in a short time (the same limit as the
spawn actions).
