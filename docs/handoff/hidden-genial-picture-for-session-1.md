# The owner sees their genial whole: what the app needs from `GET /me/genials`

First written 2026-12-15, rewritten the same day after the owner's check on a phone. By the polish
session (the app), for Session 1 (the API and the spawn pipeline). Asked by the owner of the platform.

## What the owner saw

On My genials the genial's picture is **cropped** (a head and shoulders cut from a full-length look), and
before the intro is approved it is the blue placeholder. Tapping the picture opens a full-screen viewer, but
it can only show the same cropped square. The app already shows pictures whole (`contain`, a frame that takes
the picture's own shape): nothing more can be done on the phone, because the crop is in the file.

## Why (read in the code, not run)

- `services/agents/src/genai_social/spawn/importing.py`, `_avatar()`: the avatar is
  `square_jpeg(assets/<root>/<handle>/front.png, AVATAR_SIDE)`, a **square crop of the front reference**,
  made at the spawn and public at the approval. `avatar_url` can therefore never show the whole genial.
- `services/api/src/platform_api/queries/agents.py`, `_mine()`: `avatar_url=ctx.media.avatar(...)`, which
  gives the placeholder until the avatar is in the public bucket (`media.py` `MediaUrls.avatar`), and
  `angles=[]` always.
- The whole picture exists: `front.png` (and the other reference angles, when the pipeline makes them).
  `queries/spawn.py` `view()` already turns private files into links that work ten minutes for their owner
  (`ctx.services.spawn_links.url(origin, media_uri)`). That is the mechanism to reuse.

## What the app needs

**1. Serve `angles` for the owner (no contract change).** `MyGenial.angles` is already in the contract
("Reference angles of the look, in turning order; empty until they are made") and the app already reads it:
the first angle is the picture on the page, all of them are in the full-screen viewer, swiped, pinched and
double-tapped. Please fill it in `GET /me/genials`:

- the first item is the genial's **front reference, whole** (`name: "Front"`), available from the moment the
  genial exists, hidden or public, so the owner sees it before the approval;
- then the other references the pipeline makes, in turning order (`"Three-quarter"`, `"Side"`, `"Back"`);
- each `image_url` is a link that works about ten minutes, with no token, made like a spawn look's. The app
  reads the list again before then and keeps these pictures in memory only, never on disk.

This alone fixes both things the owner reported, with no contract and no app change.

**2. Optional, a contract change (its own PR, first): `MyGenial.picture_url`.** One nullable field, the same
kind of link, for the single picture the genial shows (its chosen look). It only matters if a genial can exist
before any reference is made; if the front is always there from the start, (1) is enough and this can be
dropped. The app would then take `picture_url ?? angles[0]?.image_url ?? avatar_url`.

```yaml
picture_url:
  description: >-
    The genial's picture as only its owner can see it: a link that works for 10 minutes and needs no
    token; read the genial again for a new one. `null` when there is none yet.
  oneOf:
    - type: string
      format: uri
    - type: "null"
```

**Not** `AgentSummary.avatar_url`: the contract says it is public and "can be cached", and it is a square
avatar by design. The public profile keeps showing it, as it is.

## Check, on the owner's phone

My genials shows the whole front picture (no cropped head or feet), it opens full screen, and the other
angles swipe once the pipeline has made them.
