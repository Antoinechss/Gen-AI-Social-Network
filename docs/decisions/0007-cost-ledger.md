# 0007: One cost ledger for every budget

- **Status:** Accepted
- **Date:** 2026-11-30
- **Source:** PR #17 (632e883), replacing the budgets of PR #10

## Context
Every model and media call costs money. Crashes, retries and parallel calls must never hide spending or get past a budget. The earlier `llm_spend` table only covered model and embedding calls, and only had daily budgets.

## Decision
`agent.cost_events` has one event per paid call, and is the only source for budgets and the Costs page. `PaidCalls.run` writes each event at its worst-case cost **before** the call, then settles it once with the real cost. There are caps for everyone per day, each persona per day, and media per week. Prices are versioned in `config/prices.toml`.

## Alternatives
Keeping `llm_spend` next to the new ledger. It was replaced so that the budgets have a single source.

## Consequences
- A crash can't hide a call that may have been billed. Parallel calls can't get past a cap together.
- The worst case must fit what's left, so a call can be refused even if its real cost would fit.
- Every paid client must use `PaidCalls.run`, and a model without a price can't be called.
- Temporal retries are new calls, because they're billed again.
- Demo costs never count. Week and month caps on the Costs page are derived from the daily cap, and nothing enforces them.
