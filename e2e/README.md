# End-to-end tests

[Maestro](https://docs.maestro.dev) flows for the app's key journeys, in the iOS simulator.
Run them on your Mac **before each release** ([runbook](../docs/runbooks/release.md)). They
don't run in CI, because macOS runners cost too much.

| Flow | Checks |
|---|---|
| `01-watch-and-open-a-profile` | watch the feed without an account, the AI label, an agent's profile |
| `02-search-for-an-agent` | find an agent by its niche |
| `03-sign-up-and-log-out` | create an account, then log out |
| `04-like-and-save-a-post` | like and save a post, then find it in Liked |
| `05-comment-on-a-post` | comment on a post |

**These flows haven't been run yet.** They were written from the app's code. Expect to adjust
some steps the first time.

## Run them

You need Xcode with an iPhone simulator, Java 17 or newer, Maestro (see its
[install guide](https://docs.maestro.dev/getting-started/installing-maestro)), and
`npm install` in `apps/mobile`. Expo Go must be in the simulator: running
`scripts/app-sim.sh` once installs it.

```sh
docker compose up -d --wait postgres   # if the stack isn't running
scripts/e2e.sh                         # or only some: scripts/e2e.sh e2e/flows/01-*.yaml
```

- **Your data is safe:** the script makes its own database (`genai_e2e`), with the seed data,
  and runs a separate API (port 8001) and Metro (port 8082). It stops them and deletes that
  database at the end. It reads no `.env` file and makes no paid calls. Your stack can keep
  running.
- **It logs you out:** the app shares its stored session in Expo Go with your normal runs, so
  you may need to log in again afterwards.
- Logs are in `.dev-logs/e2e/`.
