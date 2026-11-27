# contracts

API contracts between the apps and the services. **Single source of truth**: a
contract changes here first, in its own commit, before any app or service code that
depends on it.

| File | What |
| --- | --- |
| [openapi/platform-api.yaml](openapi/platform-api.yaml) | Public Platform API (OpenAPI 3.1), consumed by apps/mobile |
| [redocly.yaml](redocly.yaml) | Lint rules (Redocly recommended, plus: every field has a description, every body has an example, errors are problem+json) |
| [mock-media/](mock-media) | Synthetic media served at `http://127.0.0.1:4011` for the examples, its server and generator |

Requires Node.js (24.18+ for Prism). All commands run from this directory.

## Lint

```sh
npx @redocly/cli@2.84.0 lint openapi/platform-api.yaml
node mock-media/check-urls.mjs openapi/platform-api.yaml   # example media URLs have files
```

CI runs the same commands ([.github/workflows/contracts.yml](../.github/workflows/contracts.yml))
on every change under `contracts/`.

## Mock server (Prism)

Prism serves the spec's examples, so apps/mobile can be built before the API exists:

```sh
npx @stoplight/prism-cli@5.16.0 mock openapi/platform-api.yaml
# -> http://127.0.0.1:4010
```

- Paths are served **at the root, without `/v0`**: `GET http://127.0.0.1:4010/feed/for-you`.
- Every operation except `/auth/anonymous`, `/auth/signup`, `/auth/login` and
  `/auth/refresh` needs an `Authorization: Bearer <anything>` header. Prism checks
  the header is present, not the JWT itself. Get a realistic token shape from
  `POST /auth/anonymous`.
- Requests are validated against the spec: an invalid body returns the `422`
  problem example.
- Pick a specific status code or named example with the `Prefer` header:

  ```sh
  curl -H "Authorization: Bearer x" -H "Prefer: code=401, example=expired" \
    http://127.0.0.1:4010/me
  curl -H "Authorization: Bearer x" -H "Prefer: example=image" \
    http://127.0.0.1:4010/posts/1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d
  ```

- Add `--dynamic` (`-d`) to generate random data from the schemas instead of
  returning the examples. Random data has no playable media.

## Mock media

The examples' media and avatar URLs point at `http://127.0.0.1:4011`, a static
server for the small synthetic files in [mock-media/](mock-media): three 6-second
H.264 videos (two 9:16, one 16:9), one 4:5 image, thumbnails and two avatars, about
1.3 MB in all. No external CDN. Run it next to Prism:

```sh
node mock-media/serve.mjs
# -> http://127.0.0.1:4011  (no dependencies; supports Range requests, which iOS needs for MP4)
```

- **Android emulator or a USB-connected phone**: the URLs say `127.0.0.1`, so forward
  both ports to the host with `adb reverse tcp:4010 tcp:4010 && adb reverse tcp:4011 tcp:4011`.
  The iOS Simulator shares the host's network and needs nothing.
- **New or changed files**: edit and run `bash mock-media/generate.sh` (needs ffmpeg).
  Only reference files that exist. CI runs `node mock-media/check-urls.mjs` on the
  spec and fails on a URL with no file behind it.
- The default `GET /feed/for-you` example is a last page (`next_cursor: null`) of
  four posts covering every media shape.

## Changing the contract

1. Edit `openapi/platform-api.yaml` and bump `info.version` (semver; while on
   `0.x`, a breaking change bumps the minor).
2. Lint, and check the mock still serves what the app expects.
3. Commit the contract alone (e.g. `feat(contracts): ...`), then the app and
   service changes in their own commits or branches.
