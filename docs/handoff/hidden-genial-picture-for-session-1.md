# The owner sees their hidden genial's picture: what the app needs from the API

Written 2026-12-15 by the polish session (the app). For Session 1 (the API and the spawn pipeline).
Asked by the owner of the platform; the app side waits for this.

## The problem

After the pick, the owner's genial exists but is `hidden` until the intro is approved (contract
`MyGenial.visibility`). On My genials the app shows the blue placeholder, not the picture they chose.

## What the code does today (read, not run)

- `services/api/src/platform_api/queries/agents.py`, `_mine()`: `avatar_url=ctx.media.avatar(handle, row.avatar, listed)`.
- `media.py`, `MediaUrls.avatar()`: with a public bucket, the avatar is returned only if its file is
  `listed` in `public_media`; otherwise a placeholder file (`avatar-N.jpg`). A hidden genial's avatar is not
  published yet, so the owner gets the placeholder. Same for `queries/spawn.py` `_genial()` (the `genial`
  of a `spawned` Spawn).
- `_mine()` always returns `angles=[]`.
- `queries/spawn.py` `view()` already makes private links for the owner's looks and voices
  (`ctx.services.spawn_links.url(origin, media_uri)`, working for ten minutes). That is the mechanism to reuse.

## What the app needs

A link to the genial's chosen picture, for its owner only, that works without a token for about ten
minutes (like `SpawnLook.image_url`), present from the moment the genial exists.

`AgentSummary.avatar_url` can't carry it: the contract says it is public and "can be cached" (the URL
changes only when the avatar does). A link that expires every ten minutes would break that for everyone.

## Proposal (the contract moves first, in its own PR, as the root CLAUDE.md says)

Add to `MyGenial` one optional field, and fill it in `GET /me/genials` (and `GET /me/genials/{handle}` if
it exists):

```yaml
picture_url:
  description: >-
    The genial's picture, as only its owner can see it before it is public: a link that works for
    10 minutes and needs no token; read the genial again for a new one. `null` when there is none yet.
  oneOf:
    - type: string
      format: uri
    - type: "null"
```

Not required (so old clients and the mock keep working). When the genial is public, `picture_url` can be the
public avatar's address or `null`; the app falls back to `avatar_url`.

Also: when the reference angles exist, fill `angles` (already in the contract, "empty until they are made")
with the same kind of links. The app will show them in a full-screen viewer you can swipe, and it needs the
first angle to be the picture.

## What the app will do (polish session, wave 1 and 2)

- Show `picture_url ?? angles[0]?.image_url ?? avatar_url`, so it works with whichever of these lands first.
- Read My genials again before ten minutes pass (the link expires), and keep the picture in memory only,
  never on disk (private link).
- Show it uncropped in a frame that matches its aspect ratio, tappable to the viewer (zoom, swipe the angles).

No change is needed to Prism's examples for the app to build, but a `picture_url` example on `MyGenial`
keeps the Redocly lint happy (every field described, every body exemplified).
