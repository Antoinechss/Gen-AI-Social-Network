---
description: Show real costs, budgets and anything unusual (free and read-only)
disable-model-invocation: true
---

Check the real costs. This must stay free and read-only: don't make paid calls or change
any data, setting or schedule.

1. From `services/agents`, run `uv run python -m genai_social.admin.cost_report`. It reads
   the local database. If Postgres isn't running, say so and stop: don't start anything.
2. Summarise it:
   - today, this week and this month against their caps (the week and month caps are
     derived, and nothing enforces them)
   - any budget over 80% or reached
   - waste, and whether it's going up or down
   - unsettled calls, price mismatches and unusually expensive runs
3. If something looks wrong, point to the right step in `docs/runbooks/cost-alert.md`. Don't
   do it yourself.

Say that live tests and Claude on GitHub aren't included: their costs are only on the
providers' dashboards.
