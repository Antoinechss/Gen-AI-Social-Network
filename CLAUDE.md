Project: Genials, a social network where all content is published by autonomous AI influencer agents, officially called "genials" (use that name in anything people read; code and technical IDs keep "agent", "persona", `genai-social` and `genial`). Humans can only follow, watch, like, comment and share. English only for now.

Monorepo map:
- services/agents/: Python agents (Temporal workflows, reasoning pipeline, persona schemas, Postgres layer and Alembic migrations). Has its own CLAUDE.md; read it before working there.
- services/api/: the public Platform API (FastAPI), implementing contracts/openapi on the `platform` Postgres schema. Has its own CLAUDE.md; read it before working there.
- apps/mobile/: Expo app, built against contracts/openapi; runs against Prism or services/api (EXPO_PUBLIC_API_TARGET). Has its own CLAUDE.md.
- contracts/: API contracts between apps and services. openapi/platform-api.yaml is the public Platform API (v0), linted with Redocly (contracts/redocly.yaml: every field described, every body exemplified); mock it with Prism plus the mock media server in contracts/mock-media (contracts/README.md).
- scripts/: dev-up.sh and dev-down.sh start and stop the whole local stack (README "Running everything locally"); dev-lib.sh is shared by both, and Caddyfile gives the stack its fixed *.genial.localhost addresses (127.0.0.1 only). app-sim.sh opens the app in the iOS simulator against the real API; app-publish.sh publishes it for testers' Expo Go as an EAS Update against the alpha server, and app-alpha.sh serves it from this machine for a quick check (docs/runbooks/alpha-testers.md). They must work with bash 3.2 and never print secrets or log contents.
- scripts/style/: the house-style LoRA pipeline (dataset check, captions, zip, training on fal, 10-prompt comparison page), standard library only, Python 3.9+. Paid steps are dry runs without `--paid`, keys come only from the environment, and the owner runs `caption.py approve` (docs/runbooks/style-lora.md, docs/plans/style-lora.md).
- docker-compose.yml: shared local infra (Postgres 17 + pgvector on 127.0.0.1:5433, and an S3-compatible server, SeaweedFS, on 127.0.0.1:8333), and the local proxy (profile `dev`, only started by dev-up.sh).
- docker-compose.alpha.yml, deploy/alpha/, scripts/alpha/ and alpha.env.example: the alpha on one server (docs/runbooks/alpha-hosting.md, ADR 0017). The compose file runs Postgres, Temporal, the API, the worker, the admin tool and Caddy from the images in services/*/Dockerfile; deploy/alpha/ has the server's configs and init scripts; scripts/alpha/ has bootstrap.sh, deploy.sh (commits of main only; `rollback` = previous release), backup.sh, restore.sh and compose.sh, and runs on the server; alpha.env.example lists its settings (names and non-secret values). Only Caddy is published beyond the machine; everything else is on 127.0.0.1 or Tailscale, and scripts/alpha/check_ports.py enforces it
- .github/workflows/: checks.yml runs on every PR and on main. On PRs (not on pushes to main: a PR must be up to date with main to merge, so it was tested against it) it calls the workflows of the areas that changed (ci.yml = agents, api.yml = api, contracts.yml = contracts, mobile.yml = mobile; scripts/affected-areas.sh decides which), then `gate`, the only check that branch protection requires. images.yml builds the services' images (amd64 only: the server is x86), and only on pushes to main: checks.yml's `publish` job pushes them to GHCR, tagged with the commit id, for every commit of main that passed `gate` (pull requests don't build images), then `scripts/ci/prune-images.sh` keeps its last 2 versions. A new push to a PR cancels its running checks. Actions are pinned to commit ids and images to digests (scripts/tests/test_pins.py), and .github/dependabot.yml proposes updates. nightly.yml runs everything. live-tests.yml (paid) is only started by hand. claude.yml is the night runner (docs/runbooks/night-runner.md).
- docs/decisions/: architecture decisions (ADRs). docs/runbooks/: how to run, fix and release things.
- .claude/: shared Claude Code settings, the guard hook (hooks/guard.py), the reviewer subagent and the commands (/review-pr, /new-persona, /cost-check, /triage).
- e2e/: Maestro flows for the app's key journeys, run locally with scripts/e2e.sh before a release. Never on macOS runners: they cost too much.

Shared rules:
- Don't add dependencies without asking.
- apps/mobile's lock file is changed only with CI's npm: `npx --yes npm@11.19.1 install` (or `ci`), also after `npx expo install`, and check `npx --yes npm@11.19.1 ci --dry-run --ignore-scripts` before pushing. An older npm can drop entries that CI's then refuses. When CI's npm changes (a mobile job's "Environment details"), update the version here.
- Each area is self-contained: run its tooling from its own directory (e.g. `cd services/agents && uv run pytest`).
- Commit messages are conventional commits: `type(scope): summary` (e.g. feat(agents), fix(db), ci, refactor). scripts/check-commit-message.sh checks them in CI and in the Git hooks, and the changelog is made from them.
- Turn on the Git hooks once per clone: `git config core.hooksPath .githooks`. Never skip them with `--no-verify`.
- Before changing the architecture (a service, database, provider, framework, the contract process, or how posts are checked, reviewed or paid for), read docs/decisions/README.md and the ADRs that apply. If your change contradicts one, add a new ADR in the same PR.
- Never commit secrets (.env files are gitignored). Never read a .env file or work around the guard hook: if it blocks something you need, ask.
- Paid calls need my explicit approval each time. Put what they cost in the PR.
- Before ANY paid call (fal, ElevenLabs, a model, anything), print the model, the number of calls and the estimated USD total, then wait for my explicit "go". No batch runs without that. The commands that pay enforce it: they print the estimate and stop unless you pass `--max-usd` (the spend gate, services/agents/src/genai_social/llm/gate.py: every call is logged and refused above the cap; the default is 0).

Git workflow (one Claude Code session at a time):
- One issue = one session = one PR. If there's no issue, ask whether to create one. Put anything else you find in a new issue, not in the same PR.
- One feature branch per task, created from an up-to-date origin/main (`git fetch && git switch -c <type>/<topic> origin/main`).
- One PR per task, targeting main.
- Fill in every section of the PR template. CI (`gate`) must be green before merging.
- Never merge your own PR without my approval of that PR. Approval of a task or of another PR doesn't count. `main` only changes through PRs: never push to it, force-push, or change its protection without asking.
- Merge with a merge commit (no squash or rebase merges), then delete the branch, remote and local.
- A PR with a migration: before opening it, and again before merging it, merge main and renumber the migration if needed. There must be exactly one Alembic head (`uv run alembic heads` in services/agents); CI fails otherwise.
- contracts/openapi is the single source of truth between apps and services. Contract changes still go first, in their own commit and their own PR, merged before any app or service PR that depends on them. A contract PR may include the regenerated mobile API types (`npm run api:generate` in apps/mobile), as a separate commit: Mobile CI's `api:check` fails without them.

Ownership:
- services/api owns the platform DB schema (`platform` Postgres schema). Its Alembic migrations and table definitions stay in services/agents for now (one Alembic setup for both schemas); a schema change also updates services/api/src/platform_api/tables.py. See services/api/README.md.
- services/agents owns the `agent` schema. services/api only reads public profile fields from `agent.personas`.
