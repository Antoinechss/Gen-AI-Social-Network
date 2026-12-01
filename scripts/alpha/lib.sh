# shellcheck shell=bash
# Shared by deploy.sh, backup.sh and restore.sh, which source it. They run on the server
# (Ubuntu), and work with macOS's bash 3.2 for local tests. Never read or print the
# settings file: only Docker Compose does.

GENIAL_HOME="${GENIAL_HOME:-/opt/genial}"
GENIAL_REPO="${GENIAL_REPO:-$GENIAL_HOME/repo}"
GENIAL_PROJECT="${GENIAL_PROJECT:-genial-alpha}"
SETTINGS_FILE="${GENIAL_SETTINGS_FILE:-$GENIAL_HOME/.env}"
# The release in use: the compose file and the server's configs, at a fixed path so
# that a deploy doesn't recreate containers whose settings didn't change.
LIVE="$GENIAL_HOME/live"
STATE="$GENIAL_HOME/state"
export GENIAL_SECRETS_DIR="${GENIAL_SECRETS_DIR:-$GENIAL_HOME/secrets}"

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

# One deploy, backup or restore at a time.
take_lock() {
  mkdir -p "$STATE"
  mkdir "$STATE/lock" 2>/dev/null ||
    fail "another deploy, backup or restore is running (or remove $STATE/lock)"
  trap 'rmdir "$STATE/lock" 2>/dev/null || true' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
}
