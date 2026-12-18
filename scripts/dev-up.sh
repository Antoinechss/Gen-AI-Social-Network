#!/usr/bin/env bash
# Starts the local stack in the background: Postgres, the S3 storage server, the
# Temporal dev server, the agents worker, the Platform API, the admin tool and a proxy
# that gives them fixed addresses (scripts/Caddyfile). Stop it with scripts/dev-down.sh.
#
# Logs go to .dev-logs/. If something fails to start, what was started is stopped again
# (except Postgres and the storage). This script never prints a secret, nor anything
# from the logs.
#
# DEV_API_HOST=0.0.0.0 lets phones on your Wi-Fi reach the API (default: 127.0.0.1).
# For generated media there too, see "Running everything locally" in the README.
set -euo pipefail
# Job control: without it, bash makes background processes ignore SIGINT, which the
# worker needs to stop cleanly. It also keeps Ctrl-C here from reaching them.
set -m
umask 077 # the logs and the Temporal database are only readable by you

# shellcheck source=scripts/dev-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/dev-lib.sh"

AGENTS="$ROOT/services/agents"
API="$ROOT/services/api"
TEMPORAL_DB="$HOME/temporal-dev.db"
API_HOST="${DEV_API_HOST:-127.0.0.1}"
START_TIMEOUT_S=60

# The services must use this project's own environments and the server started here.
unset VIRTUAL_ENV GENAI_ENV_FILE API_ENV_FILE
export TEMPORAL_ADDRESS=127.0.0.1:7233 TEMPORAL_NAMESPACE=default PYTHONUNBUFFERED=1

fail() {
  echo "dev-up: $*" >&2
  exit 1
}

# The local embedder keeps its model here, so it is downloaded once (about 65 MB).
export GENAI_EMBEDDER_CACHE_DIR="${GENAI_EMBEDDER_CACHE_DIR:-$HOME/.cache/genial/fastembed}"

# The dev stack uses fake LLM and media, and the local embedder (free, on the CPU). A paid
# backend is for one run, on purpose: name it on the command line AND add
# GENAI_DEV_ALLOW_PAID=1. A value in services/agents/.env can't turn one on (an
# environment variable beats the file).
for var in GENAI_LLM_BACKEND GENAI_EMBEDDER_BACKEND GENAI_MEDIA_BACKEND; do
  value="$(printenv "$var" || true)"
  free=fake
  [ "$var" = GENAI_EMBEDDER_BACKEND ] && free=local
  if [ -n "$value" ] && [ "$value" != fake ] && [ "$value" != "$free" ] \
    && [ "${GENAI_DEV_ALLOW_PAID:-}" != 1 ]; then
    fail "$var=$value is a paid backend: add GENAI_DEV_ALLOW_PAID=1 to use it on purpose"
  fi
  export "$var=${value:-$free}"
done

# --- Checks, before anything is started ---

for tool in docker uv curl; do
  command -v "$tool" >/dev/null || fail "$tool isn't installed"
done

missing=""
for env_file in services/agents/.env services/api/.env; do
  [ -f "$ROOT/$env_file" ] || missing="$missing $env_file"
done
[ -z "$missing" ] || fail "missing$missing. Copy the .env.example next to each one and fill it in"

# The installed Temporal CLI, or else the copy the Python SDK downloads for the tests
# (only if it's ours: temporary directories can be shared).
TEMPORAL="$(command -v temporal || true)"
if [ -z "$TEMPORAL" ]; then
  for candidate in "${TMPDIR:-/tmp}"/temporal-sdk-python-*; do
    if [ -x "$candidate" ] && [ -O "$candidate" ]; then TEMPORAL="$candidate"; fi
  done
fi
[ -n "$TEMPORAL" ] || fail "the Temporal CLI isn't installed: brew install temporal"

for name in $SERVICES; do
  [ -z "$(running_pid "$name")" ] || fail "$name is already running: run scripts/dev-down.sh first"
done
for port in 80 7233 8233 8000 8400; do
  if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
    fail "port $port is already in use by something dev-up didn't start"
  fi
done

docker info >/dev/null 2>&1 || fail "Docker isn't running"

echo "Installing dependencies..."
(cd "$AGENTS" && uv sync --frozen --quiet)
(cd "$API" && uv sync --frozen --quiet)

# Both checks only name what's wrong, never a value.
(cd "$AGENTS" && .venv/bin/python - <<'PY') || fail "fix services/agents/.env"
import sys
from genai_social.settings import MissingCredentials, Settings

try:
    settings = Settings()
    settings.check_credentials()
except MissingCredentials as exc:
    sys.exit(f"dev-up: {exc}")
except ValueError:
    sys.exit("dev-up: services/agents has an invalid setting")
token = settings.admin_token
if token is None or not token.get_secret_value().strip():
    sys.exit("dev-up: GENAI_ADMIN_TOKEN is missing (generate one: openssl rand -hex 32)")
PY
(cd "$API" && .venv/bin/python - <<'PY') || fail "fix services/api/.env"
import sys
from platform_api.settings import InvalidConfiguration, Settings

try:
    Settings().check()
except InvalidConfiguration as exc:
    sys.exit(f"dev-up: {exc}")
except ValueError:
    sys.exit("dev-up: services/api has an invalid setting")
PY

# --- Start ---

mkdir -p "$LOGS"
chmod 700 "$LOGS"

ready=""
cleanup() {
  local status=$?
  trap - EXIT
  if [ -z "$ready" ]; then
    echo "dev-up: not everything started, stopping the rest" >&2
    compose stop proxy >/dev/null 2>&1 || true
    stop_services >&2
    [ "$status" -ne 0 ] || status=1
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# start <service> <directory> <command...>
start() {
  local name="$1" directory="$2" pid
  shift 2
  echo "Starting $name..."
  cd "$directory"
  nohup "$@" >"$LOGS/$name.log" 2>&1 </dev/null &
  pid=$!
  disown "$pid" # so bash doesn't report when it stops
  cd "$ROOT"
  # shellcheck disable=SC2046
  printf '%s\n%s\n' "$pid" "$(echo $(started_at "$pid"))" >"$LOGS/$name.pid"
}

# wait_for <service> <check...>: until the check succeeds, while the service runs.
wait_for() {
  local name="$1" tries=0
  shift
  until "$@" >/dev/null 2>&1; do
    [ -n "$(running_pid "$name")" ] || fail "$name stopped: see .dev-logs/$name.log"
    tries=$((tries + 1))
    [ "$tries" -le $((START_TIMEOUT_S * 2)) ] ||
      fail "$name isn't ready after ${START_TIMEOUT_S}s: see .dev-logs/$name.log"
    sleep 0.5
  done
  # Still ours, and not another process that answered instead.
  [ -n "$(running_pid "$name")" ] || fail "$name stopped: see .dev-logs/$name.log"
}

# responds <status> <url>
responds() {
  [ "$(curl -s -o /dev/null -m 5 -w '%{http_code}' "$2")" = "$1" ]
}

temporal_ready() {
  "$TEMPORAL" operator cluster health --address "$TEMPORAL_ADDRESS" | grep -q SERVING &&
    responds 200 http://127.0.0.1:8233/
}

# Temporal lists the workers that poll it as <pid>@<host>.
worker_ready() {
  "$TEMPORAL" task-queue describe --task-queue agents --address "$TEMPORAL_ADDRESS" |
    grep -q " $(running_pid worker)@"
}

echo "Starting Postgres..."
compose up -d --wait postgres >"$LOGS/postgres.log" 2>&1 ||
  fail "Postgres isn't healthy: see .dev-logs/postgres.log"
(cd "$AGENTS" && .venv/bin/python -m alembic current --check-heads) >"$LOGS/migrations.log" 2>&1 ||
  fail "the database isn't up to date: run 'uv run alembic upgrade head' in services/agents" \
    "(details: .dev-logs/migrations.log)"

echo "Starting storage..."
compose up -d --wait s3 >"$LOGS/s3.log" 2>&1 ||
  fail "the storage server isn't healthy: see .dev-logs/s3.log"
(cd "$AGENTS" && .venv/bin/python -m genai_social.media buckets) >>"$LOGS/s3.log" 2>&1 ||
  fail "the storage buckets can't be created: see .dev-logs/s3.log"

start temporal "$ROOT" "$TEMPORAL" server start-dev \
  --db-filename "$TEMPORAL_DB" --log-level warn
wait_for temporal temporal_ready

start worker "$AGENTS" .venv/bin/python -m genai_social.agents.workflows.worker
wait_for worker worker_ready

# Locally, plans and Sparks can be bought (simulated); the alpha leaves it off.
export API_SIMULATED_PURCHASES="${API_SIMULATED_PURCHASES:-true}"
# Locally, share links are made too (the alpha leaves it off: its links open nothing yet).
export API_SHARING_ENABLED="${API_SHARING_ENABLED:-true}"
# Locally, emails are not sent: the fake sender logs them (codes included) in the API's log.
export API_EMAIL_LOG_FAKE="${API_EMAIL_LOG_FAKE:-true}"
start api "$API" .venv/bin/python -m uvicorn --factory platform_api.app:create_app \
  --host "$API_HOST" --port 8000
wait_for api responds 401 http://127.0.0.1:8000/v0/me # up, and asking for a token

start admin "$AGENTS" .venv/bin/python -m genai_social.admin
wait_for admin responds 200 http://127.0.0.1:8400/login

# Through the proxy: each address must reach its own service.
proxy_ready() {
  responds 200 http://admin.genial.localhost/login &&
    responds 302 http://costs.genial.localhost/ &&
    responds 401 http://api.genial.localhost/v0/me
}

echo "Starting proxy..."
compose up -d --force-recreate proxy >"$LOGS/proxy.log" 2>&1 ||
  fail "the proxy didn't start: see .dev-logs/proxy.log"
tries=0
until proxy_ready; do
  tries=$((tries + 1))
  [ "$tries" -le "$START_TIMEOUT_S" ] ||
    fail "the proxy isn't ready after ${START_TIMEOUT_S}s: run 'docker compose logs proxy'"
  sleep 1
done

ready=yes

cat <<INFO

Everything is up:
  Admin        http://admin.genial.localhost
  Costs        http://costs.genial.localhost
  API          http://api.genial.localhost/v0
Admin and Costs each ask for GENAI_ADMIN_TOKEN (in services/agents/.env).
Temporal UI: http://127.0.0.1:8233    App in the iOS simulator: scripts/app-sim.sh

Logs: .dev-logs/    Stop: scripts/dev-down.sh
First time, or after changing personas or schedule settings, in services/agents:
  uv run python -m genai_social.agents.workflows.sync_schedules --apply
INFO
