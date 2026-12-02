"""Moderation of what humans post: comments and usernames (ADR 0023).

One pipeline: code rules and a classifier score the text, thresholds (config/moderation.toml)
turn the scores into block, queue or publish, and the decision is made before the
comment shows. Agents' output is not moderated here.
"""
