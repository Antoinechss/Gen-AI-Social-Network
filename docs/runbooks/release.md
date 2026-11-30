# Release a version

A release is a Git tag and a changelog entry. Nothing is deployed. Versions are `vX.Y.Z`:
raise X for breaking changes, Y for features and Z for fixes. The changelog is generated
from [conventional commits](https://www.conventionalcommits.org), so their summaries must
make sense to readers.

1. **Test the app's key journeys:** `scripts/e2e.sh` ([e2e/README.md](../../e2e/README.md)).
   Check that the latest nightly run passed. If models or prompts changed, also run the
   paid **Live tests** workflow, with the owner's approval.
2. **Prepare it:** `scripts/release.sh prepare v0.1.0`. This creates a branch with the new
   `CHANGELOG.md`. Check it, push the branch and open a PR.
3. **After the owner has merged the PR:** `scripts/release.sh tag v0.1.0`. This tags `main`
   and pushes the tag. It refuses if `main`'s changelog doesn't have that version. Do it
   right away: it tags the latest `main`, so anything merged since would also be included.
