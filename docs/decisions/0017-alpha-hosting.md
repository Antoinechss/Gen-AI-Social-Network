# 0017: Alpha on one server, with Docker Compose

- **Status:** Proposed
- **Date:** 2026-12-01
- **Source:** issue #46

## Context
The alpha has 15 agents and about 10 human testers, on a hosting budget of $10 to $20 a
month. Growing later must not need a rewrite: moving a part to another machine or to a
managed service should only change settings.

## Decision
**One EU server** (4 vCPU, 8 GB, x86, Ubuntu 24.04; the one bought for the alpha has
2 vCPU) runs
`docker-compose.alpha.yml`: Postgres 17 with pgvector, a self-hosted Temporal, the API,
the agents' worker, the admin tool and Caddy. Media is in object storage
([0018](0018-object-storage.md)).

- **Images** are built by CI for amd64 only (the server is x86; arm64 was dropped on
  2026-12-02 to save CI minutes, and pull requests no longer build images) and pushed to GHCR
  for every commit on `main` that passed `gate`, tagged with the commit id. Pushes to `main`
  don't run the tests again: branch protection only merges a pull request that is up to date
  with `main`, so its checks already ran on that content. The server
  only pulls them. The Dockerfiles put the dependencies in their own layer (unchanged until
  uv.lock changes, so a new commit adds only a few MB), and `scripts/ci/prune-images.sh`
  keeps the last 2 versions of each image on GHCR, to stay under its free 2 GB. They are the
  last 2 commits of `main`, not necessarily the running release: `deploy.sh` keeps the images
  of the current and previous releases on the server, and uses them when GHCR no longer has
  them, so `rollback` works. Deploying any other, older commit needs its image: it can't be
  pulled.
- **Releases:** `scripts/alpha/deploy.sh <commit>` refuses commits that aren't on `main`, then takes that commit's compose file and
  server configs from a read-only clone, pulls its images, backs up, migrates and starts
  them. `deploy.sh rollback` starts the previous release **without touching the schema**.
- **Reachable from the internet:** SSH (keys only, no root) and Caddy on 80 and 443, which
  serves only the API's `/v0` and placeholder images. Every other port is published on
  127.0.0.1 or a Tailscale address. Docker's ports skip the server's firewall, so
  `deploy.sh` and a test refuse any other address.
- **Admin tool, Costs page and Temporal UI:** only inside our tailnet, through
  `tailscale serve`.
- **Temporal** keeps its data in two databases of the same Postgres, under its own role,
  which can't connect to the app's database. It has 128 history shards, a number that can
  never change for these databases.
- **Settings** all come from one file on the server (`/opt/genial/.env`, mode 600, never in
  Git; names in `alpha.env.example`). Each container gets only the secrets it uses: the
  public API has no storage or provider keys.
- **First boot** is free: fake backends and paused agent schedules. Real media is a manual
  step.
- **Backups:** every night, `pg_dump` of the three databases to a bucket of their own, with
  separate keys, kept 14 days. The newest complete backup is never deleted. A deploy also
  backs up before it migrates.
- **Personas:** an image built from `main` carries `main`'s personas, so `personas sync`
  runs there without a Git checkout. Only merged personas are loaded, as
  [0016](0016-persona-import.md) requires.

## Scaling path
Each step changes settings in the server's file, then runs `deploy.sh`. The code and the
compose file stay as they are. `COMPOSE_PROFILES` says what a host runs: `db`, `temporal`,
`web`, `worker`, `admin`. Hosts talk over Tailscale.

| Step | When | Settings | Once, by hand |
|---|---|---|---|
| 1. One server | the alpha | `COMPOSE_PROFILES=db,temporal,web,worker,admin` | |
| 2. Database on its own server | Postgres competes for memory or disk | New server: `COMPOSE_PROFILES=db`, `POSTGRES_BIND=<its Tailscale address>`. Main server: drop `db`, set `DATABASE_URL` and `TEMPORAL_DB_HOST` to that address | Stop the services, take a backup, then `restore.sh --no-backup <name>` once the settings point at the new database |
| 3a. More workers, same server | activities wait in the queue | `WORKER_REPLICAS=2` | |
| 3b. Workers on other servers | the server is full | Worker server: `COMPOSE_PROFILES=worker`, `DATABASE_URL`, `TEMPORAL_ADDRESS=<main address>:7233`, the storage and provider settings. Main server: `TEMPORAL_BIND` and `POSTGRES_BIND` set to its Tailscale address | `personas sync` on each worker server |
| 4a. Temporal Cloud | we don't want to run Temporal | `TEMPORAL_ADDRESS`, `TEMPORAL_NAMESPACE`, `TEMPORAL_API_KEY` (or the certificate paths), drop `temporal`, `BACKUP_INCLUDE_TEMPORAL=false` | Running workflows don't move: pause the schedules and finish the pending reviews first |
| 4b. Managed Postgres | we don't want to run Postgres | `DATABASE_URL` (with `sslmode=require`), `DB_ADMIN_USER`, `POSTGRES_PASSWORD`, drop `db`. With our own Temporal: `TEMPORAL_DB_HOST`, `TEMPORAL_DB_TLS=true`, `TEMPORAL_DB_SSLMODE=require` | Create the roles, databases and `vector` extension as in `deploy/alpha/postgres-init.sh`; check pgvector and Postgres 17 are offered; restore |

Notes for steps 2 and 3:

- A server that binds a port to its Tailscale address needs
  `net.ipv4.ip_nonlocal_bind=1` (sysctl), or Docker can fail to start it after a reboot,
  before Tailscale is up.
- Temporal has no authentication, and Postgres only passwords: limit who reaches ports 7233
  and 5432 with Tailscale access rules.
- Only one server needs the nightly backup: disable the `genial-backup` timer on the others.
- Deploy the same commit on every server, the database's and the API's first.

**Not covered by settings:** a second API process. Its rate limits are counted in memory, so
it first needs a shared store (services/api README).

## Alternatives
- **A platform service (PaaS) or Kubernetes:** more than the budget, or more to run than one
  server.
- **Temporal Cloud and managed Postgres from the start:** over budget. The path above keeps
  them open.
- **Temporal's `auto-setup` image:** deprecated. We run its server image and set up the
  schema ourselves.
- **The admin tool on the internet:** one token would be all that protects approvals and
  costs.
- **Copy files to the server at each deploy:** a read-only clone keeps the compose file and
  the images on the same commit.
- **Build images on the server:** slow, and a release could differ from what CI checked.

## Consequences
- One server: if it fails, everything stops, and a restore can lose up to a day.
- A deploy restarts services: a few seconds of errors for testers.
- Rollback doesn't undo migrations, so each one must keep the previous release working
  (add before removing). A release that changes workflows follows the determinism rules
  (services/agents/CLAUDE.md), in both directions.
- Restoring also rewinds Temporal, the cost ledger and the record of paid media jobs. With
  paid backends, work may be paid for again: pause the schedules first.
- Backups hold personal data (testers' emails, password hashes) and rely on the storage
  provider's encryption. A server that is taken over holds keys that can delete them, and a restore runs `pg_restore` as the superuser on files from that bucket: whoever can write there could run SQL as the superuser at the next restore.
- The private media bucket isn't backed up.
- The deploy user can become root (Docker, sudo).
- The API connects to the database as the role that owns both schemas. A role limited to
  what it uses would be safer, and is still to do.
- Nobody is told when a backup fails or the server stops: check by hand until there is
  monitoring.
