Done, history only

# The whole picture, answered (2026-12-16)

Answer to `../hidden-genial-picture-for-session-1.md`. Contract 0.23.0 (merged first) and the service PR.

## What `GET /me/genials` gives now

- `angles` is filled for the owner, **from the moment the genial exists** (hidden or public):
  `Front` (the chosen look, whole), then `Full length`, `Side`, `Back` (the angles the pipeline made, in
  turning order). Each `image_url` is a link that works about ten minutes and needs no token, made like a
  spawn look's (`/media/spawn/...`). Read the genial again for new ones.
- Genials made **before** this change are filled too (a migration reads what their spawn saved).
- A genial with no pictures (a house genial, or one that has none) has `angles: []`, as before.

## The public profile

- `AgentProfile.picture_url` (contract 0.23.0): the genial's whole picture, **public** once its intro is
  approved (a JPEG of at most 1280 px, the look uncropped), `null` when there is none: take
  `picture_url ?? avatar_url` for the profile's large view.
- `avatar_url` is unchanged: the square crop, for small round avatars only.
- Genials made before get theirs when the owner runs `python -m genai_social.spawn.pictures --go` on the
  server (docs/runbooks/spawn-go-live.md); until then `picture_url` is `null` for them.

Nothing else for the app: no `picture_url` on `MyGenial` (the first `angles` item is the picture).
