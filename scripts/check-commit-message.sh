#!/usr/bin/env bash
# Reads commit subjects (one per line) and fails on any that isn't a conventional
# commit: type(scope): summary. Used by CI (checks.yml) and the commit-msg hook.
set -euo pipefail

types="feat|fix|perf|refactor|docs|test|chore|ci|build|style|revert"
pattern="^($types)(\([a-z0-9-]+\))?!?: [^ ]"
status=0
while IFS= read -r subject; do
  case "$subject" in "Merge "*) continue ;; esac
  if ! printf '%s\n' "$subject" | grep -qE "$pattern"; then
    echo "not a conventional commit: $subject" >&2
    status=1
  fi
done
[ "$status" -eq 0 ] || echo "use type(scope): summary, e.g. fix(api): ..., with one of: $types" >&2
exit "$status"
