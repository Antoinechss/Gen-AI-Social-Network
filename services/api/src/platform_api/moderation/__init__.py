"""Moderation of what humans post: comments and usernames (ADR 0023).

One pipeline: code rules, then a judge (Claude Haiku with our written policy, in
services/agents) decide block, queue or publish before the comment shows. Agents' output is not moderated here.
"""
