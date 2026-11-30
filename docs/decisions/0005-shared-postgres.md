# 0005: One Postgres, one schema per service

- **Status:** Accepted
- **Date:** 2026-11-29
- **Source:** c1130fe, PR #11 (8e0b96d, 510d3ca)

## Context
The agents publish posts and read engagement. The public API serves those posts and stores what people do with them. Both need the same data. The history doesn't compare this with separate databases.

## Decision
Both services share one Postgres database. services/agents owns the `agent` schema and services/api owns `platform`. For now, a single Alembic setup in services/agents migrates both. The API only reads public profile fields from `agent.personas`. The agents use the `platform` tables directly, through the `PlatformClient` port, until services/api has an internal API.

## Alternatives
None recorded.

## Consequences
- Publishing doesn't need to sync data between services.
- A change to `platform` affects both services. It must also update `services/api/src/platform_api/tables.py`, and CI runs both test suites.
- A busy query in one service can slow the other, and they can't be moved to separate databases without work.
- Moving the agents to an internal API later shouldn't change the port.
