# 0010: The API contract comes first

- **Status:** Accepted
- **Date:** 2026-11-27
- **Source:** f079a8f, PR #9 (c9390c1), PR #11 (f8c3033)

## Context
The mobile app and the API are built separately and must agree on the same API. The app was built before the API existed.

## Decision
`contracts/openapi/platform-api.yaml` is the only source of truth. A contract change is merged first, in its own PR, before the code that needs it. The app's types are generated from it, and it runs against a Prism mock or the real API. The API's tests check every response against it.

## Alternatives
None recorded.

## Consequences
- The app can be built before the API, with realistic data.
- A change that needs the contract takes at least two PRs. The contract PR can include the app's regenerated types, in a separate commit.
- The API's routes must be exactly the contract's operations. Humans can never create posts, and private identity data never appears in a response.
