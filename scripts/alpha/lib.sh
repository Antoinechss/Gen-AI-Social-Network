# shellcheck shell=bash
# Shared by deploy.sh, backup.sh and restore.sh, which source it. They run on the server
# (Ubuntu), and work with macOS's bash 3.2 for local tests. Never read or print the
# settings file: only Docker Compose does.

ALPHA_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GENIAL_HOME="${GENIAL_HOME:-/opt/genial}"
GENIAL_REPO="${GENIAL_REPO:-$GENIAL_HOME/repo}"
GENIAL_PROJECT="${GENIAL_PROJECT:-genial-alpha}"
SETTINGS_FILE="${GENIAL_SETTINGS_FILE:-$GENIAL_HOME/.env}"
# The release in use: the compose file and the server's configs, at a fixed path so
# that a deploy doesn't recreate containers whose settings didn't change.
LIVE="$GENIAL_HOME/live"
STATE="$GENIAL_HOME/state"
export GENIAL_SECRETS_DIR="${GENIAL_SECRETS_DIR:-$GENIAL_HOME/secrets}"
export GENIAL_EXPORTS_DIR="${GENIAL_EXPORTS_DIR:-$GENIAL_HOME/exports}"
export GENIAL_MUSIC_DIR="${GENIAL_MUSIC_DIR:-$GENIAL_HOME/music}"

fail() {
  echo "$(basename "$0"): $*" >&2
  exit 1
}

# file_mode <file>: its permissions, e.g. 600.
file_mode() { stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1"; }

check_settings_file() {
  [ -f "$SETTINGS_FILE" ] ||
    fail "there is no $SETTINGS_FILE: see docs/runbooks/alpha-hosting.md"
  [ "$(file_mode "$SETTINGS_FILE")" = 600 ] ||
    fail "$SETTINGS_FILE holds secrets: run chmod 600 $SETTINGS_FILE"
}

current_tag() { cat "$STATE/current" 2>/dev/null || true; }
previous_tag() { cat "$STATE/previous" 2>/dev/null || true; }

# compose <arguments...>: on the release in $LIVE, with the images of $IMAGE_TAG.
# GENIAL_COMPOSE_OVERRIDE adds a second compose file (local tests only).
compose() {
  local files
  files=(-f "$LIVE/docker-compose.alpha.yml")
  if [ -n "${GENIAL_COMPOSE_OVERRIDE:-}" ]; then
    files+=(-f "$GENIAL_COMPOSE_OVERRIDE")
  fi
  IMAGE_TAG="${IMAGE_TAG:?}" docker compose -p "$GENIAL_PROJECT" \
    --project-directory "$LIVE" --env-file "$SETTINGS_FILE" "${files[@]}" "$@"
}

# has_service <name>: whether this host runs it (COMPOSE_PROFILES). Tools don't count.
has_service() { printf '%s\n' "$SERVICES" | grep -qx "$1"; }

load_services() {
  SERVICES="$(compose config --services)" || fail "the compose file or settings are invalid"
}

# Nothing but Caddy may be published beyond this machine: Docker's ports skip the
# firewall. CHECK_PORTS is a script of the release that is running this, never of the one
# being installed (deploy.sh copies it first).
CHECK_PORTS="${CHECK_PORTS:-$ALPHA_DIR/check_ports.py}"
check_ports() {
  compose config --format json | python3 -I "$CHECK_PORTS" ||
    fail "nothing was started: fix the addresses in $SETTINGS_FILE"
}

# One deploy, backup or restore at a time. A lock that an interrupted run left (a
# reboot, kill -9) is taken over once its process is gone: otherwise it would stop the
# nightly backups, and nobody is told.
take_lock() {
  local owner
  mkdir -p "$STATE"
  if ! mkdir "$STATE/lock" 2>/dev/null; then
    owner="$(cat "$STATE/lock/pid" 2>/dev/null || true)"
    if [ -n "$owner" ] && kill -0 "$owner" 2>/dev/null; then
      fail "another deploy, backup or restore is running (process $owner)"
    fi
    echo "$(basename "$0"): taking over a lock left by a run that stopped" >&2
    rm -rf "${STATE:?}/lock"
    mkdir "$STATE/lock" 2>/dev/null || fail "another run took the lock first"
  fi
  echo $$ >"$STATE/lock/pid"
  trap 'rm -rf "${STATE:?}/lock"' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
}
