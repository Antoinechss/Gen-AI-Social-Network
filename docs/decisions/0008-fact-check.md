# 0008: Fact checks with code, then Sonnet

- **Status:** Accepted
- **Date:** 2026-11-30
- **Source:** PRs #19 (2ee607d, 4268b6f) and #22 (eb175ef, 1a64bb7)

## Context
An error in a knowledge post becomes public misinformation. In run 3, a fact check on Haiku accepted "a solar day" of 243 Earth days for Venus. That's its sidereal rotation, and the numbers showing this were in the post's own quotes.

## Decision
Knowledge posts only use quotes that code found in pages it really fetched. The fact check has two parts:
1. **Code** checks that each number is in a quote with the same unit and qualifiers (solar or sidereal, average or maximum, "first"...). If it fails, the model isn't called.
2. **Sonnet** (the frontier tier) checks every claim that the post states against the quotes.

Posts that got through and known-good posts are kept in `services/agents/tests/fact_check_cases/`.

## Alternatives
- **Haiku for the model part**, which missed the error above. That was one run, so it doesn't prove that Sonnet is always better.
- **Only a model, or only code.** Code can't tell what a number is about, and a model can miss a wrong qualifier.

## Consequences
- In the live tests, a check cost about $0.007 on Sonnet. Run 3's checks cost about $0.0008 each on Haiku.
- The code part rejects anything it can't match, so it can reject a correct post. Issue #23 will measure how often.
- A misleading quote still leads to a misleading post. Human review stays necessary ([0006](0006-human-review.md)).
- A case's expected result never changes just to make a test pass.
