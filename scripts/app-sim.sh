#!/usr/bin/env bash
# Opens the app in the iOS simulator, against the real local API (not the Prism mock).
# Start the stack first with scripts/dev-up.sh. Ctrl-C stops Metro, which only this
# machine can reach.
#
# scripts/app-sim.sh --clear also clears Metro's cache (slower), if the app looks stale.
set -euo pipefail

# shellcheck source=scripts/simulator-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/simulator-lib.sh"

APP="$(cd "$(dirname "${BASH_SOURCE[0]}")/../apps/mobile" && pwd)"
EXPO_GO=host.exp.Exponent

fail() {
  echo "app-sim: $*" >&2
  exit 1
}

clear=""
case "$*" in
  "") ;;
  --clear) clear=--clear ;;
  *) fail "unknown arguments: $* (usage: scripts/app-sim.sh [--clear])" ;;
esac

command -v xcrun >/dev/null || fail "Xcode isn't installed (it's only available on macOS)"
devices="$(xcrun simctl list devices available 2>/dev/null)" ||
  fail "Xcode isn't ready. Accept its license (sudo xcodebuild -license), then open it once"
# An iPhone that's already running, or else the first one. Expo also picks one that's
# already running.
iphones="$(printf '%s\n' "$devices" | grep iPhone || true)"
[ -n "$iphones" ] || fail "there's no iPhone simulator. Download one: xcodebuild -downloadPlatform iOS"
iphone="$(printf '%s\n' "$iphones" | grep '(Booted)' | head -n 1 || true)"
[ -n "$iphone" ] || iphone="$(printf '%s\n' "$iphones" | head -n 1)"
device="$(printf '%s\n' "$iphone" | grep -oE '[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}')" ||
  fail "couldn't read the simulator's id"

command -v node >/dev/null || fail "Node.js isn't installed"
[ -x "$APP/node_modules/.bin/expo" ] || fail "run 'npm install' in apps/mobile first"

status="$(curl -s -o /dev/null -m 5 -w '%{http_code}' http://127.0.0.1:8000/v0/me || true)"
[ "$status" = 401 ] || fail "the API isn't running: run scripts/dev-up.sh first"

# Expo gives up if the app takes too long to open. Expo Go's first launch after the
# simulator starts is the slow part, so do it now, before Metro also uses the CPU.
echo "Starting the simulator..."
xcrun simctl bootstatus "$device" -b >/dev/null || fail "the simulator didn't start"
show_simulator "$device" ||
  fail "couldn't open Simulator or DeviceHub in Xcode: check 'xcode-select -p'"
if xcrun simctl get_app_container "$device" "$EXPO_GO" >/dev/null 2>&1; then
  echo "Starting Expo Go..."
  tries=1
  until xcrun simctl launch "$device" "$EXPO_GO" >/dev/null 2>&1; do
    [ "$tries" -lt 5 ] || fail "Expo Go didn't start"
    tries=$((tries + 1))
    sleep 2
  done
else
  echo "Expo will install Expo Go first. If opening the app then times out, run this again."
fi

cd "$APP"
# These win over .env.local. The empty ones can't point the app to another server.
export EXPO_PUBLIC_API_TARGET=api EXPO_PUBLIC_API_URL="" EXPO_PUBLIC_MOCK_HOST=""
# --localhost: Metro only listens on 127.0.0.1. By default, the whole network can reach it.
# shellcheck disable=SC2086 # empty, or a single option
exec node_modules/.bin/expo start --ios --localhost $clear
