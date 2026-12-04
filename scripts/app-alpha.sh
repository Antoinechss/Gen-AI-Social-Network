#!/usr/bin/env bash
# Serves the app to Expo Go on testers' phones, pointed at the alpha server
# (docs/runbooks/alpha-testers.md). It runs as long as this window does: Ctrl-C stops it.
#
#   scripts/app-alpha.sh            for phones on this machine's Wi-Fi
#   scripts/app-alpha.sh --tunnel   for phones elsewhere, or on a Wi-Fi that blocks them,
#                                   through an ngrok tunnel (needs @expo/ngrok, once:
#                                   `npm install -g @expo/ngrok@4.1.3`)
set -euo pipefail

APP="$(cd "$(dirname "${BASH_SOURCE[0]}")/../apps/mobile" && pwd)"
API=https://api.genialsocial.app/v0

fail() {
  echo "app-alpha: $*" >&2
  exit 1
}

tunnel=""
case "$*" in
  "") ;;
  # Named: a bare --tunnel starts Expo's own tunnel instead.
  --tunnel) tunnel="--tunnel ngrok" ;;
  *) fail "unknown arguments: $* (usage: scripts/app-alpha.sh [--tunnel])" ;;
esac

command -v node >/dev/null || fail "Node.js isn't installed"
[ -x "$APP/node_modules/.bin/expo" ] || fail "run 'npm install' in apps/mobile first"

status="$(curl -s -o /dev/null -m 15 -w '%{http_code}' "$API/me" || true)"
[ "$status" = 401 ] || fail "the alpha API doesn't answer as expected at $API (got $status)"

# These win over .env.local. The empty one can't point media to a mock.
export EXPO_PUBLIC_API_TARGET=api EXPO_PUBLIC_API_URL="$API" EXPO_PUBLIC_MOCK_HOST=""

cd "$APP"
# --clear: Expo puts these values in the bundle, so an older one mustn't be reused.
# $tunnel is empty or two words: left unquoted on purpose.
# shellcheck disable=SC2086
exec npx --no-install expo start --clear $tunnel
