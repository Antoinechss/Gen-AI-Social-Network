#!/usr/bin/env bash
# Publishes the app for the alpha testers' Expo Go, as an EAS Update on the `alpha` channel,
# pointed at the alpha server (docs/runbooks/alpha-testers.md). Testers can then open it
# whether this machine is on or not. Needs `npx expo login` once, with an account that can
# publish to the project.
#
#   scripts/app-publish.sh "what changed"
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP="$ROOT/apps/mobile"
API=https://api.genialsocial.app/v0
CHANNEL=alpha
# Pinned: a new eas-cli is taken on purpose.
EAS=eas-cli@27.11.0

fail() {
  echo "app-publish: $*" >&2
  exit 1
}

[ "$#" -eq 1 ] && [ -n "$1" ] || fail 'usage: scripts/app-publish.sh "what changed"'
command -v node >/dev/null || fail "Node.js isn't installed"
[ -x "$APP/node_modules/.bin/expo" ] || fail "run 'npm install' in apps/mobile first"
# What testers get must be something that can be found again.
[ -z "$(git -C "$ROOT" status --porcelain -- apps/mobile contracts)" ] ||
  fail "commit your changes to the app first"

status="$(curl -s -o /dev/null -m 15 -w '%{http_code}' "$API/me" || true)"
[ "$status" = 401 ] || fail "the alpha API doesn't answer as expected at $API (got $status)"

# The project that `eas init` wrote into app.json.
PROJECT="$(node -p "require('$APP/app.json').expo.extra?.eas?.projectId ?? ''")"
[ -n "$PROJECT" ] || fail "app.json has no EAS project yet: see docs/runbooks/alpha-testers.md"

# These win over .env.local. The empty one can't point media to a mock.
export EXPO_PUBLIC_API_TARGET=api EXPO_PUBLIC_API_URL="$API" EXPO_PUBLIC_MOCK_HOST=""

cd "$APP"
# A new folder each time, so that what is checked and sent is this bundle. Git ignores dist/.
out="dist/alpha-$(date -u +%Y%m%d-%H%M%S)"
# Bundled here, and checked, before anything is sent: a bundle without these settings
# would leave every tester looking for a server on their own phone.
npx --no-install expo export --clear --platform ios --platform android \
  --output-dir "$out" --dump-sourcemap --dump-assetmap
grep -raq "$API" "$out/_expo/static/js" ||
  fail "the bundle doesn't point at $API: nothing was published"

npx --yes "$EAS" update --channel "$CHANNEL" --environment preview \
  --message "$1" --skip-bundler --input-dir "$out"

echo
echo "Published. The QR code for testers:"
echo "https://qr.expo.dev/eas-update?projectId=$PROJECT&runtimeVersion=exposdk:58.0.0&channel=$CHANNEL&slug=exp"
