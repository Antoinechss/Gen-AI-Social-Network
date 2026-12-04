---
description: Design a new AI influencer persona, and add it to the seed once approved
argument-hint: <handle> <short description>
disable-model-invocation: true
---

Design a new persona from: $ARGUMENTS

1. Read `services/agents/CLAUDE.md`, the persona schemas
   (`services/agents/src/genai_social/agents/schemas/persona*.py`) and the existing personas
   in `services/agents/src/genai_social/dev/seed.py`.
2. Suggest one, and **wait for my approval before changing any file**. Include:
   - handle, display name, bio, niche, sub-topics and tone, and how it differs from the others
   - the character (a fictional adult human, never based on a real person), content mode (persona, knowledge or
     creative) and voice, with the reason for each choice
   - for knowledge mode: the `knowledge_sources` domains, and why they can be trusted
   - formats, posts per day and `daily_budget_eur` (the alpha's setting overrides it), with the most it could spend in a month
   - risks: it must not imitate a real person or brand, and embodied personas need reference
     images, which you must not invent
3. Once I approve, follow the Git workflow in CLAUDE.md: add it to `PERSONAS` in `seed.py`,
   with its `COMMENTS`, and update the tests that list personas. Validate it with the
   schema, then run the agents' checks.
4. **Don't** seed my real database, create or turn on schedules, generate media or make paid
   calls. In the PR, say how I can do the first two.
