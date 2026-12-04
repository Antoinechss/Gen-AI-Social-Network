#!/usr/bin/env bash
# Runs the app's key journeys (e2e/flows) in the iOS simulator, with Maestro, before a
# release. See e2e/README.md. With arguments, runs only those flows.
#
# It uses its own database, API and Metro, which are removed at the end, so the dev
# database never gets test accounts or comments: agents would read them. It needs
# Postgres, but not the rest of the stack.
set -euo pipefail
set -m # each service gets its own process group, so that all of it can be stopped

# shellcheck source=scripts/simulator-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/simulator-lib.sh"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EXPO_GO=host.exp.Exponent
DATABASE=genai_e2e
DATABASE_URL="postgresql+psycopg://genai:genai@localhost:${GENAI_DB_PORT:-5433}/$DATABASE"
API_PORT=8001
METRO_PORT=8082
APP_URL="exp://127.0.0.1:$METRO_PORT?__expo_disable_fab=1&__expo_disable_auto_launch=1&__expo_disable_onboarding=1"
MOBILE="$ROOT/apps/mobile"
LOGS="$ROOT/.dev-logs/e2e"

fail() {
  echo "e2e: $*" >&2
  exit 1
}

cd "$ROOT"
for tool in maestro xcrun uv node curl openssl; do
  command -v "$tool" >/dev/null || fail "$tool isn't installed (see e2e/README.md)"
done
[ -x "$MOBILE/node_modules/.bin/expo" ] || fail "run 'npm install' in apps/mobile first"
for port in $API_PORT $METRO_PORT; do
  if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then fail "port $port is in use"; fi
done
devices="$(xcrun simctl list devices available 2>/dev/null)" || fail "Xcode isn't ready"
iphones="$(printf '%s\n' "$devices" | grep iPhone || true)"
[ -n "$iphones" ] || fail "there's no iPhone simulator. Download one: xcodebuild -downloadPlatform iOS"
iphone="$(printf '%s\n' "$iphones" | grep '(Booted)' | head -n 1 || true)"
[ -n "$iphone" ] || iphone="$(printf '%s\n' "$iphones" | head -n 1)"
device="$(printf '%s\n' "$iphone" | grep -oE '[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}')" ||
  fail "couldn't read the simulator's id"

# Never read a .env file: no real keys, and never the dev database.
unset VIRTUAL_ENV
export GENAI_ENV_FILE=/dev/null API_ENV_FILE=/dev/null
export GENAI_DATABASE_URL="$DATABASE_URL" API_DATABASE_URL="$DATABASE_URL"

# database create|drop: only ever touches $DATABASE.
database() {
  (cd "$ROOT/services/api" && uv run --frozen python - "$1" "$DATABASE" <<'PY')
import os
import sys

import psycopg
from sqlalchemy.engine import make_url

action, name = sys.argv[1:]
assert name == "genai_e2e"
url = make_url(os.environ["API_DATABASE_URL"])
url = url.set(drivername="postgresql", database="postgres")
with psycopg.connect(
    url.render_as_string(hide_password=False), autocommit=True, connect_timeout=5
) as connection:
    connection.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    if action == "create":
        connection.execute(f'CREATE DATABASE "{name}"')
PY
}

mkdir -p "$LOGS"
pids=""
created=""
cleanup() {
  local status=$? pid
  trap - EXIT INT TERM
  for pid in $pids; do
    kill -TERM -- "-$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
  done
  if [ -n "$created" ]; then database drop >/dev/null 2>&1 || echo "e2e: couldn't remove $DATABASE" >&2; fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# wait_for <what> <check...>: for up to 2 minutes.
wait_for() {
  local what="$1" tries=0
  shift
  until "$@" >/dev/null 2>&1; do
    tries=$((tries + 1))
    [ "$tries" -lt 120 ] || fail "$what isn't ready: see .dev-logs/e2e"
    sleep 1
  done
}
responds() { [ "$(curl -s -o /dev/null -m 5 -w '%{http_code}' "$2")" = "$1" ]; }

echo "Creating a temporary database..."
created=yes
database create >"$LOGS/database.log" 2>&1 ||
  fail "Postgres isn't reachable: run 'docker compose up -d --wait postgres' (log: .dev-logs/e2e)"
(
  cd "$ROOT/services/agents"
  uv run --frozen alembic upgrade head
  uv run --frozen python -m genai_social.dev.seed
) >>"$LOGS/database.log" 2>&1 || fail "couldn't prepare the database: see .dev-logs/e2e"

echo "Starting a separate API and Metro..."
cd "$ROOT/services/api"
API_JWT_SECRET="$(openssl rand -hex 32)" API_RATE_LIMITS=false \
  uv run --frozen python -m uvicorn --factory platform_api.app:create_app \
  --host 127.0.0.1 --port "$API_PORT" >"$LOGS/api.log" 2>&1 </dev/null &
pids="$pids $!"
cd "$MOBILE"
CI=1 EXPO_PUBLIC_API_TARGET=api EXPO_PUBLIC_MOCK_HOST="" \
  EXPO_PUBLIC_API_URL="http://127.0.0.1:$API_PORT/v0" \
  node_modules/.bin/expo start --localhost --port "$METRO_PORT" \
  >"$LOGS/metro.log" 2>&1 </dev/null &
pids="$pids $!"
cd "$ROOT"
wait_for "the API" responds 401 "http://127.0.0.1:$API_PORT/v0/me"
wait_for "Metro" responds 200 "http://127.0.0.1:$METRO_PORT/status"

echo "Starting the simulator and Expo Go..."
xcrun simctl bootstatus "$device" -b >/dev/null || fail "the simulator didn't start"
xcrun simctl get_app_container "$device" "$EXPO_GO" >/dev/null 2>&1 ||
  fail "Expo Go isn't installed in the simulator: run scripts/app-sim.sh once"
# Only to watch: the flows run without its window.
show_simulator "$device" || true
wait_for "Expo Go" xcrun simctl launch "$device" "$EXPO_GO"
# The first bundle can take a while: build it before the flows' own time limits start.
wait_for "opening the app" xcrun simctl openurl "$device" "$APP_URL"
wait_for "the app" grep -q '"GET /v0/feed/' "$LOGS/api.log"

if [ "$#" -eq 0 ]; then set -- "$ROOT"/e2e/flows/*.yaml; fi
failed=""
for flow in "$@"; do
  echo "=== $(basename "$flow")"
  maestro --device "$device" test -e "APP_URL=$APP_URL" "$flow" || failed="$failed $(basename "$flow")"
done
[ -z "$failed" ] || fail "failed:$failed"
echo "All the flows passed."
