"""Moderation of what humans post (ADR 0023): a Claude Haiku judge with our written policy
(config/moderation_policy.md), a small authenticated server for services/api to call, and
a fake for tests and development. Every call goes through PaidCalls, so it is in the
cost ledger and under the global budget."""
