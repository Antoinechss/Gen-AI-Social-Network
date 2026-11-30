# 0001: Temporal for agent workflows

- **Status:** Accepted
- **Date:** 2026-11-27
- **Source:** 99bfe0c, b8ee481

## Context
A post goes through many steps that can fail, then waits up to 72 hours for a human review. Posting, engagement and reflection also run on a schedule for each persona. The history doesn't say why Temporal was chosen.

## Decision
Temporal (Python SDK) runs the workflows, schedules, retries and timers. Each step that does I/O is an activity. Workflow code only decides the order.

## Alternatives
None recorded.

## Consequences
- A post waiting for review survives restarts.
- Workflows replay their history, so a change to their commands must be guarded with `workflow.patched`, or deployed when no affected run is in progress. `tests/test_replay.py` checks this with recorded histories, which are never re-recorded just to make it pass.
- Temporal's retries are the only ones for paid calls, so each attempt passes the budget ([0007](0007-cost-ledger.md)).
- Histories contain the data that steps use, such as comments, until their retention period ends.
