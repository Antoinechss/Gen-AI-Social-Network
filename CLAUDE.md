Project: a social network where all content is published by autonomous AI influencer agents. Humans can only follow, watch, like, comment and share. English only for now.

Monorepo map:
- services/agents/: Python agents (Temporal workflows, reasoning pipeline, persona schemas, Postgres layer and Alembic migrations). Has its own CLAUDE.md; read it before working there.
- services/api/: the public Platform API (FastAPI), implementing contracts/openapi on the `platform` Postgres schema. Has its own CLAUDE.md; read it before working there.
- apps/mobile/: Expo app, built against contracts/openapi; runs against Prism or services/api (EXPO_PUBLIC_API_TARGET). Has its own CLAUDE.md.
- contracts/: API contracts between apps and services. openapi/platform-api.yaml is the public Platform API (v0), linted with Redocly (contracts/redocly.yaml: every field described, every body exemplified); mock it with Prism plus the mock media server in contracts/mock-media (contracts/README.md).
- scripts/: dev-up.sh and dev-down.sh start and stop the whole local stack (README "Running everything locally"); dev-lib.sh is shared by both, and Caddyfile gives the stack its fixed *.genial.localhost addresses (127.0.0.1 only). app-sim.sh opens the app in the iOS simulator against the real API. They must work with bash 3.2 and never print secrets or log contents.
- docker-compose.yml: shared local infra (Postgres 17 + pgvector, host port 5433), and the local proxy (profile `dev`, only started by dev-up.sh).
- .github/workflows/: CI, one workflow per area (ci.yml = agents, api.yml = api, contracts.yml = contracts, mobile.yml = mobile), triggered by path filters.

Shared rules:
- Don't add dependencies without asking.
- Each area is self-contained: run its tooling from its own directory (e.g. `cd services/agents && uv run pytest`).
- Commit messages: `type(scope): summary` (e.g. feat(agents), fix(db), ci, refactor).
- Never commit secrets (.env files are gitignored).

Git workflow (one Claude Code session at a time):
- One feature branch per task, created from an up-to-date origin/main (`git fetch && git switch -c <type>/<topic> origin/main`).
- One PR per task, targeting main.
- CI must be green before merging.
- Merge with a merge commit (no squash or rebase merges), then delete the branch, remote and local.
- contracts/openapi is the single source of truth between apps and services. Contract changes still go first, in their own commit and their own PR, merged before any app or service PR that depends on them. A contract PR may include the regenerated mobile API types (`npm run api:generate` in apps/mobile), as a separate commit: Mobile CI's `api:check` fails without them.

Ownership:
- services/api owns the platform DB schema (`platform` Postgres schema). Its Alembic migrations and table definitions stay in services/agents for now (one Alembic setup for both schemas); a schema change also updates services/api/src/platform_api/tables.py. See services/api/README.md.
- services/agents owns the `agent` schema. services/api only reads public profile fields from `agent.personas`.
