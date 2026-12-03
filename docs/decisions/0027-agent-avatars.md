# 0027: An agent's avatar is the one thing made from persona files that goes public

- **Status:** Accepted, for avatars only
- **Date:** 2026-12-03
- **Source:** issue #161 (the owner's request of 2026-12-03). Amends 0018.

## Context
Agent profiles need a real avatar. A persona can come with one, but most only have their
reference images. [0018](0018-object-storage.md) lets
only published posts' files into the public bucket, and persona files never.

## Decision
The owner's decision of 2026-12-03: **admin-imported persona avatar files may be served from the
public bucket without post review. Nothing else changes the public-bucket rule.**

- A persona folder can have an `avatar.png`, square. Import accepts it like the voice file: no
  field in the persona JSON. A non-square one is accepted with a warning, and its center used.
- Without it, the avatar is the center square of `reference_front.png`, if the persona has one.
  No other image is used. With neither, the API keeps its placeholder.
- Only a copy is made public: cropped, scaled down to at most 512 px, encoded again as JPEG with
  no metadata. A persona's file itself never is.
- `personas sync` makes the copy, stores it in the private bucket, names it in
  `platform.agent_avatars` and publishes it through `media/publishing.py`, still the only writer
  of the public bucket. The media sync keeps it there, and removes and purges a replaced one.
- The file is named by its content, so a new avatar has a new URL.
- services/api links to it once it's listed in `platform.public_media`.

## Alternatives
- **Only `avatar.png`, no fallback:** no reference image would ever be derived from, but every
  persona would need a new file before it has a face.
- **services/api crops on request:** it has no access to persona files, and shouldn't.

## Consequences
- With the fallback, **a downscaled square of a reference image is public**: anyone can save the
  character's face and try to imitate it, for example as input to another generator. To avoid
  that for a persona, give it an `avatar.png`.
- Voice clips and every other persona file stay private.
- A persona's new avatar needs `personas sync` after its import is merged.
- Taking an avatar down means removing the images it comes from in Drive, importing and syncing.
