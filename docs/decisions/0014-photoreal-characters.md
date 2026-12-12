# 0014: Photoreal characters, with safeguards

- **Status:** Accepted, amended by [0034](0034-cartoon-genials.md) for new genials. [0022](0022-faceless-personas-use-the-same-pipeline.md) amends it: animals, other
  characters and mascots get their own safeguard words in prompts.
- **Date:** 2026-12-01
- **Source:** the owner's decision, issue #37

## Context
Photoreal characters were disabled because they could pass as real people. The team's first
persona for the demo, `livia_explores`, is photoreal.

## Decision
`art_style: "photoreal"` is allowed, with these rules:
- **Fictional adults only,** never based on a real person. Photoreal prompts ask for an
  adult. The import (#38) must require a rights confirmation for the reference images and
  voice clip. It's recorded in the import's manifest, not in the persona schema.
- **In every prompt that generates an embodied persona,** whatever its style: "fictional
  person, must not resemble any real, identifiable person". `IdentityInjection` adds it, and
  paid media clients refuse prompts without it.
- **The media critique also gets the reference images** of embodied personas. It flags a
  face that looks like a celebrity or a real public figure, or that drifts from the
  references. A photoreal character who doesn't clearly look adult fails that second check
  too. Code always regenerates flagged media, whatever the model decides, and drops the post
  when its retries run out. If the references can't be read, the post fails. The model is
  told never to name or identify anyone.
- **Human review ([0006](0006-human-review.md)) and the visible "AI-generated" label** stay
  mandatory. The API only allows `ai_generated: true`.

## Alternatives
- **Keeping photoreal disabled.** The owner chose to allow it with these rules.
- **Comparing faces with a dedicated tool.** It would be a new dependency and process
  biometric data. It wasn't evaluated.

## Consequences
- **The likeness check is limited.** Models aren't meant to recognise people from their
  faces, so it can miss a likeness, above all to someone who isn't famous. Passing it doesn't
  prove that a character is fictional. The rights confirmation and human review matter more.
- These two checks haven't been tested on real media: there are no character images yet.
- Until #38 is done, nothing records the rights confirmation. Don't add a photoreal persona
  before then.
- Comparing with 5 references reserves about 1 cent more per critique. Each regeneration is
  a new paid job.
