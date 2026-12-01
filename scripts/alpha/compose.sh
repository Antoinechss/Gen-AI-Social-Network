#!/usr/bin/env bash
# Docker Compose on the release in use, on the server. For example:
#
#   compose.sh ps
#   compose.sh logs --since 1h worker
#   compose.sh run --rm tools python -m genai_social.media sync
#
# `config` is refused: it prints every setting, secrets included.
set -euo pipefail

# shellcheck source=scripts/alpha/lib.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"

for argument in "$@"; do
  case "$argument" in config | convert) fail "that would print the secrets" ;; esac
done
check_settings_file
IMAGE_TAG="$(current_tag)"
[ -n "$IMAGE_TAG" ] || fail "nothing is deployed yet"
compose "$@"
