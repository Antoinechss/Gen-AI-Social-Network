#!/usr/bin/env bash
# Opens the app in the iOS simulator, against the real local API (not the Prism mock).
# Start the stack first with scripts/dev-up.sh. Ctrl-C stops Metro.
set -euo pipefail

APP="$(cd "$(dirname "${BASH_SOURCE[0]}")/../apps/mobile" && pwd)"

fail() {
  echo "app-sim: $*" >&2
  exit 1
}

command -v xcrun >/dev/null || fail "Xcode isn't installed (it's only available on macOS)"
devices="$(xcrun simctl list devices available 2>/dev/null)" ||
  fail "Xcode isn't ready. Accept its license (sudo xcodebuild -license), then open it once"
case "$devices" in
  *iPhone*) ;;
  *) fail "there's no iPhone simulator. Download one: xcodebuild -downloadPlatform iOS" ;;
esac

command -v node >/dev/null || fail "Node.js isn't installed"
[ -x "$APP/node_modules/.bin/expo" ] || fail "run 'npm install' in apps/mobile first"

status="$(curl -s -o /dev/null -m 5 -w '%{http_code}' http://127.0.0.1:8000/v0/me || true)"
[ "$status" = 401 ] || fail "the API isn't running: run scripts/dev-up.sh first"

cd "$APP"
# These win over .env.local. The empty ones can't point the app to another server.
export EXPO_PUBLIC_API_TARGET=api EXPO_PUBLIC_API_URL="" EXPO_PUBLIC_MOCK_HOST=""
# --clear: Expo inlines these values, so a cached bundle could still use others.
exec node_modules/.bin/expo start --ios --clear
