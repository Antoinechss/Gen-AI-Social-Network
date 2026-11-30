#!/usr/bin/env bash
# Releases are tags only: nothing is deployed. See docs/runbooks/release.md.
#
#   scripts/release.sh prepare v0.1.0   # a branch with the new CHANGELOG.md
#   scripts/release.sh tag v0.1.0       # once its PR is merged: tag main
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

fail() {
  echo "release: $*" >&2
  exit 1
}

action="${1:-}" version="${2:-}"
printf '%s\n' "$version" | grep -qE '^v[0-9]+\.[0-9]+\.[0-9]+$' ||
  fail "usage: scripts/release.sh prepare|tag v1.2.3"
git fetch --quiet --tags origin
if git rev-parse --quiet --verify "refs/tags/$version" >/dev/null; then
  fail "$version already exists"
fi

case "$action" in
  prepare)
    [ -z "$(git status --porcelain)" ] || fail "commit or stash your changes first"
    git switch --quiet -c "chore/release-$version" origin/main
    changelog="$(scripts/changelog.py "$version")"
    printf '%s\n' "$changelog" >CHANGELOG.md
    git add CHANGELOG.md
    git commit --quiet -m "chore(release): $version"
    echo "Check CHANGELOG.md, then push this branch and open a PR."
    ;;
  tag)
    git show origin/main:CHANGELOG.md 2>/dev/null | grep -qF "## $version (" ||
      fail "main's CHANGELOG.md doesn't have $version: run prepare, then merge its PR"
    git tag -a "$version" -m "$version" origin/main
    git push origin "refs/tags/$version"
    ;;
  *) fail "usage: scripts/release.sh prepare|tag v1.2.3" ;;
esac
