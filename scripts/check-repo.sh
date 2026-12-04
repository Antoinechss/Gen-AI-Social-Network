#!/usr/bin/env bash
# Checks the scripts, Git hooks and Claude Code settings. Run by CI (checks.yml) and the
# pre-commit hook. shellcheck only runs where it's installed (it is in CI).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

scripts=(scripts/*.sh scripts/alpha/*.sh deploy/alpha/*.sh .githooks/*)
for script in "${scripts[@]}"; do bash -n "$script"; done
if command -v shellcheck >/dev/null; then
  shellcheck --external-sources --severity=warning "${scripts[@]}"
else
  echo "shellcheck isn't installed: skipped"
fi
python3 -m json.tool .claude/settings.json >/dev/null
python3 -m unittest discover -s scripts/tests
