# shellcheck shell=bash
# Shared by dev-up.sh and dev-down.sh, which source it. Works with macOS's bash 3.2.
#
# Each service runs in the background, with its output in .dev-logs/<name>.log. Its
# process id and start time are in .dev-logs/<name>.pid: the start time makes sure we
# never stop an unrelated process that was later given the same id.

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOGS="$ROOT/.dev-logs"
SERVICES="temporal worker api admin" # in start order; stopped in reverse
STOP_TIMEOUT_S=20

compose() { docker compose -f "$ROOT/docker-compose.yml" --profile dev "$@"; }

# started_at <pid>: when a process started; empty if it isn't running.
started_at() { LC_ALL=C ps -o lstart= -p "$1" 2>/dev/null || true; }

# running_pid <service>: its process id, if it's still running.
running_pid() {
  local pid="" started=""
  [ -f "$LOGS/$1.pid" ] || return 0
  { read -r pid && read -r started; } <"$LOGS/$1.pid" || true
  # The unquoted echo trims the spaces that ps pads its output with.
  # shellcheck disable=SC2005,SC2046
  if [ -n "$pid" ] && [ -n "$started" ] && [ "$(echo $(started_at "$pid"))" = "$started" ]; then
    echo "$pid"
  fi
}

# stop_service <service>: ask it to stop, and kill it only if it doesn't.
stop_service() {
  local name="$1" pid signal=TERM tries=0
  pid="$(running_pid "$name")"
  if [ -n "$pid" ]; then
    # The worker only shuts down cleanly (e.g. sends its last traces) on SIGINT.
    if [ "$name" = worker ]; then signal=INT; fi
    kill -s "$signal" "$pid" 2>/dev/null || true
    while [ -n "$(running_pid "$name")" ]; do
      tries=$((tries + 1))
      if [ "$tries" -gt $((STOP_TIMEOUT_S * 2)) ]; then
        echo "  $name didn't stop within ${STOP_TIMEOUT_S}s: killing it" >&2
        kill -s KILL "$pid" 2>/dev/null || true
        break
      fi
      sleep 0.5
    done
    echo "  stopped $name"
  fi
  rm -f "${LOGS:?}/${name:?}.pid"
}

stop_services() {
  local name reversed=""
  for name in $SERVICES; do reversed="$name $reversed"; done
  for name in $reversed; do stop_service "$name"; done
}
