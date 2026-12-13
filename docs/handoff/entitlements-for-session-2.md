# Entitlements for the API and the app: what PR 5c leaves you

Written 2026-12-13 by the session that builds the spawn pipeline (services/agents), for the session
that owns the API and the app. PR 5c = [ADR 0043](../decisions/0043-posting-by-entitlements.md). Nothing
here is in the contract yet: plans and Sparks endpoints are yours to design (contract first, ADR 0010).

## The table you write

`platform.genial_entitlements` (migration 0042; already mapped in `platform_api/tables.py`). One row is
**a line**:

| column | meaning |
| --- | --- |
| `persona_id` | the genial (a spawned one: its `spawns.persona_id`) |
| `kind` | `photo` or `video` |
| `per_week` / `credits` | exactly one is set. `per_week`: that many posts of the kind in each 7-day window counted from `valid_from`, until `valid_until`. `credits`: Sparks, that many one-off posts, whenever |
| `source` | `ticket` (written by the agents when the owner approves the intro: never by you), `plan`, `sparks` (`sparks` exactly when `credits` is set) |
| `source_ref` | free text for people: the plan's name, the purchase |
| `valid_from`, `valid_until` | `valid_until` is NULL for a credit and must be after `valid_from` for a weekly line |

- **A plan** is one weekly line per kind, for the time it is paid for: Alive 2 photos; Active 4 photos and 1
  video; Star 7 photos and 3 videos; Superstar 7 and 7 (`genai_social.entitlements.PLANS`). A renewal is
  new rows starting when the last ones end. Cancelling is setting `valid_until` to now.
- **Sparks** is one `credits = 1` row of the kind bought. The agents post it at the next free slot, within
  a day (inside the genial's active hours).
- **A lapsed plan** needs nothing from you: no line with room, no paid post; the genial stays public.
- The agents read the table every 5 minutes, so a purchase takes effect within about 5 minutes.
- Never write `entitlement_claims`: it is the agents' (one row per post run). A genial with a published
  post this week has used that post of its line.

## Useful to show in the app

A genial's posts left this week: for each running line, `per_week` minus the unreleased claims
(`released_at IS NULL`) whose `claimed_at` is in the line's current 7-day window (`valid_from` + n weeks),
or `credits` minus all its unreleased claims. `genai_social.db.entitlements.PostgresEntitlements.standing`
does it in Python if you want to port it.

## Also changed

- A spawned genial becomes `active` (`personas.status`) and public (`published_at`) when the owner approves
  its intro; the ticket's four weeks start at that moment.
- Videos are 25 s (`config/media.toml`), not 30.
