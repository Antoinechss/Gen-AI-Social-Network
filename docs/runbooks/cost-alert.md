# Cost alert

**Nothing sends an alert yet.** Check http://costs.genial.localhost, or run `/cost-check`
in Claude Code (it's free). Amber means over 80% of a cap, and red means it's reached.
The budgets already refuse calls that could go over a cap, so red doesn't mean that
spending continues.

## Stop spending

1. **Stop the stack:** `scripts/dev-down.sh`. Calls already sent can still be billed, and
   are counted at their worst case. Workflows continue when a worker starts again.
2. **Before starting a worker again, pause the agents' schedules.** This needs Temporal
   but no worker. From the repo root, run Temporal on its own, in its own terminal:

   ```sh
   temporal server start-dev --db-filename ~/temporal-dev.db
   ```

   Then, in another terminal:

   ```sh
   cd services/agents
   GENAI_SCHEDULES_ENABLED=false \
     uv run python -m genai_social.agents.workflows.sync_schedules --apply
   ```

   It reads personas from Postgres, so start that first: `docker compose up -d --wait
   postgres`. Check that the output says the schedules are paused. `platform-metrics` is
   separate, and free.
3. **If a key may have leaked,** or the provider shows costs that we don't, replace the key
   **now** ([rotate-api-key.md](rotate-api-key.md)). Stopping our stack doesn't stop
   someone else's calls.

## Find the cause

Open **Details** on the Costs page:

| What you see | What it can mean |
|---|---|
| Unsettled calls | A crash or timeout, counted at the worst case. Compare with the provider's dashboard. |
| Price mismatches | `config/prices.toml` is out of date. Add an entry with a new `effective_from`; never edit an old one. |
| A run with many calls | A check that keeps sending the post back. Look for the reasons in its history, in the Temporal UI. |
| An unsettled image or video | A media job that failed, or that may have been sent: see [media.md](media.md). |
| High waste | Posts that are dropped or rejected. Look at why first. |
| The provider shows more than we do | Calls made outside the stack: live tests, GitHub (Claude and live tests), or a leaked key. |

Live tests and Claude on GitHub **aren't in the ledger**. Check the providers' dashboards
for their cost.

Only raise a cap when you know the cause. Write down what happened in an issue labelled
`money`.
