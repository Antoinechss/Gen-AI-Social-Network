# Post run reasons: the one write the Engine page waits for

Written 2026-12-18 by the Platform session for the session that owns the engine
(`services/agents`). The admin's Engine page ([ADR 0061](../decisions/0061-admin-dashboard.md))
shows, per genial, the posts that were dropped or failed **and why**. The page and the table
are done and merged; nothing writes to the table yet. It is one small change, in your code.

## The table

`agent.post_run_reasons` (migration 0060, model `PostRunReasonRow` in `db/agent_tables.py`):

| column | meaning |
| --- | --- |
| `run_id` (PK) | the Temporal run id, the same value as `cost_events.run_id` |
| `persona_id` | the genial |
| `outcome` | `dropped` (the pipeline gave up, or a budget skipped a step) or `failed` (the run errored) |
| `reason` | one short line for people: `PipelineResult.reason`, the "step skipped: ..." text, or the error's message |
| `created_at` | default now |

A rejection is **not** written: its reason is on the post (`posts.rejection_reason`) and the
page already reads it there.

## Where to write it

`PostWorkflow._finish(outcome, reason, retries)` in `agents/workflows/post_workflow.py` is the one
place that knows both: it stores them in `self._status`. The run's last step, `_tag_costs(outcome)`
(called from `run`, also on the failure path), sends the outcome to the `costs_tag_outcome`
activity (`CostActivities.tag_outcome`), which already knows `activity.info().workflow_run_id`.
The least change:

1. Add `reason: str | None = None` to `TagOutcomeInput` and pass `self._status.reason` from
   `_tag_costs`. The workflow is replayed by Temporal: guard the new input with a
   `workflow.patched(...)` marker like `COST_OUTCOME_PATCH` does, so runs in flight are not broken.
2. In `tag_outcome`, when `outcome in ("dropped", "failed")` and there is a reason, insert one row
   (`INSERT ... ON CONFLICT (run_id) DO NOTHING`, since the activity is idempotent), with the
   reason cut to 500 characters. Put the insert behind the cost ledger's port, as `tag_outcome` is.

A failed run's `str(exc)` can quote a model's output or a URL: keep it short, and it is shown
as text in the admin (escaped), never interpreted.

## What the page does with it

Runs with an outcome in the cost events but no row here show "reason not recorded", so nothing is
lost if this lands late, and runs from before it never get a reason. No migration or page change
is needed on your side.
