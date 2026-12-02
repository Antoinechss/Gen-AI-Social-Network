"""Simulate N days of agents with scripted human comments: `python -m tests.simulation`.

It runs the real post, engagement and reflection workflows on Temporal's time-skipping
server, with the offline LLM, placeholder media and an in-memory world (see world.py),
so it needs no database, keys or network. Nothing paid is called.

Do not turn automatic time skipping on: the server would jump years ahead whenever the
client waits for a workflow that is only running an activity.
"""
