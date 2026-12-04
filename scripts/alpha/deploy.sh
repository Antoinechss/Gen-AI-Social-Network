#!/usr/bin/env bash
# Deploys one release, on the server. The images were built and pushed by CI: nothing is
# built here.
#
#   deploy.sh <commit>               deploy that commit's images (7 to 40 hex digits)
#   deploy.sh --no-migrate <commit>  the same, without touching the database schema
#   deploy.sh rollback               go back to the previous release, without migrating
#   deploy.sh status                 the releases, and the services
#
# --no-backup skips the backup taken before migrating.
set -euo pipefail

# shellcheck source=scripts/alpha/lib.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"

RELEASE_PATHS="docker-compose.alpha.yml deploy/alpha scripts/alpha"
SETTLE_S="${GENIAL_SETTLE_S:-20}"
KEEP_RELEASES=5

usage() {
  sed -n '2,11p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2
  exit 2
}

migrate=yes
backup=yes
target=""
while [ $# -gt 0 ]; do
  case "$1" in
    --no-migrate) migrate="" ;;
    --no-backup) backup="" ;;
    -h | --help) usage ;;
    -*) usage ;;
    *) [ -z "$target" ] || usage; target="$1" ;;
  esac
  shift
done
[ -n "$target" ] || usage

check_settings_file

# A deploy replaces $LIVE/scripts. A shell inside it, or in a folder an earlier deploy
# replaced, would leave Docker Compose without a working directory ("getwd").
moved=""
here="$(pwd -P 2>/dev/null)" || here=""
live="$(cd "$LIVE" 2>/dev/null && pwd -P)" || live="$LIVE"
case "$here/" in
  / | "$live"/*)
    cd "$GENIAL_HOME"
    moved=yes
    ;;
esac

# This script's own copy of the port check, which the release being installed can't
# change under it.
checker="$(mktemp -d)"
cp "$ALPHA_DIR/check_ports.py" "$checker/check_ports.py"
CHECK_PORTS="$checker/check_ports.py"

if [ "$target" = status ]; then
  echo "current:  $(current_tag)"
  echo "previous: $(previous_tag)"
  if [ -n "$(current_tag)" ]; then IMAGE_TAG="$(current_tag)" compose ps; fi
  exit 0
fi

take_lock

if [ "$target" = rollback ]; then
  target="$(previous_tag)"
  [ -n "$target" ] || fail "there is no previous release"
  # The database may be newer than that release: its code must cope (ADR 0017).
  migrate=""
fi
printf '%s' "$target" | grep -qE '^[0-9a-f]{7,40}$' ||
  fail "give a commit: 7 to 40 hex digits"

if [ -z "${GENIAL_SKIP_FETCH:-}" ]; then
  echo "Fetching the repository..."
  git -C "$GENIAL_REPO" fetch --quiet origin
fi
# Images are tagged with the full commit id.
tag="$(git -C "$GENIAL_REPO" rev-parse --verify --quiet "$target^{commit}")" ||
  fail "no such commit: $target"
# Only what CI checked and published: any branch of the clone could hold anything, and
# this runs its files.
git -C "$GENIAL_REPO" merge-base --is-ancestor "$tag" "${GENIAL_MAIN_REF:-origin/main}" ||
  fail "$tag isn't a commit of main"
IMAGE_TAG="$tag"

# --- The release's files, from the same commit as its images ---

release="$GENIAL_HOME/releases/$tag"
rm -rf "${release:?}"
mkdir -p "$release"
# shellcheck disable=SC2086 # a list of paths
git -C "$GENIAL_REPO" archive "$tag" -- $RELEASE_PATHS | tar -x -C "$release" ||
  fail "that commit has no alpha deployment files"

# install_files <release folder>: copy into $LIVE, keeping its paths. The scripts are
# replaced, not written over: this one may be running from there. Other files are
# written in place, so containers that mount them see the same file.
# images_here <service>...: every image of these services (at this IMAGE_TAG) is on this host.
images_here() {
  local image images
  images="$(compose config --images "$@")" || return 1
  [ -n "$images" ] || return 1
  for image in $images; do
    docker image inspect "$image" >/dev/null 2>&1 || return 1
  done
}

install_files() {
  mkdir -p "$LIVE"
  rm -rf "${LIVE:?}/scripts"
  cp -R "$1/." "$LIVE/"
}

old="$(current_tag)"
restore_files() {
  local status=$?
  # The files of the release that is recorded as current, which backups and compose.sh
  # use with its images, even if a failed deploy got further than that.
  if [ "$status" -ne 0 ] && [ -n "$old" ] && [ -d "$GENIAL_HOME/releases/$old" ]; then
    install_files "$GENIAL_HOME/releases/$old"
  fi
  rm -rf "${STATE:?}/lock" "${checker:?}"
  # The script can't move the shell it was started from.
  [ -z "$moved" ] ||
    echo "deploy.sh: your shell is in a folder that was replaced: run cd ~" >&2
  exit "$status"
}
trap restore_files EXIT

install_files "$release"
load_services
check_ports
[ -n "$SERVICES" ] || fail "this host runs nothing: set COMPOSE_PROFILES in $SETTINGS_FILE"

echo "Pulling the images of $tag..."
# The one-off commands' image too: this host may run no service that uses it.
# shellcheck disable=SC2086 # one service per word
if ! compose pull --quiet $SERVICES tools; then
  # CI only keeps the last 2 image versions on ghcr.io (scripts/ci/prune-images.sh), while
  # this host keeps the images of the current and previous releases: a rollback, or a
  # deploy of the running commit, needs no pull.
  # shellcheck disable=SC2086 # one service per word
  images_here $SERVICES tools ||
    fail "nothing was changed: can't pull. Did CI publish this commit (ghcr.io only keeps the last 2), and is Docker logged in to ghcr.io?"
  echo "Not on ghcr.io: using the images already on this host."
fi

on_failure="the services may be partly updated. To go back: deploy.sh --no-migrate ${old:-<commit>}"

# --- Databases first ---

infrastructure=""
for name in postgres temporal; do
  if has_service "$name"; then infrastructure="$infrastructure $name"; fi
done
if [ -n "$infrastructure" ]; then
  echo "Starting:$infrastructure..."
  # shellcheck disable=SC2086
  compose up -d --wait $infrastructure || fail "$on_failure"
fi

# The schema changes with the API's host, so that only one host migrates.
if [ -n "$migrate" ] && has_service api; then
  if [ -n "$backup" ] && [ -n "$old" ] && [ "$old" != "$tag" ]; then
    echo "Backing up before migrating..."
    compose run --rm -T backup create ||
      fail "the backup failed, so nothing was migrated (--no-backup skips it). $on_failure"
  fi
  echo "Migrating..."
  compose run --rm -T migrate ||
    fail "the migration failed. If the database is newer than this release, use --no-migrate. $on_failure"
fi

# --- The services ---

echo "Starting services..."
compose up -d --wait --remove-orphans || fail "$on_failure"
# A changed Caddyfile is a changed file, not a changed setting.
if has_service caddy; then
  compose up -d --wait --force-recreate --no-deps caddy || fail "$on_failure"
fi

if has_service worker; then
  echo "Syncing schedules..."
  compose run --rm -T tools python -m genai_social.agents.workflows.sync_schedules --apply ||
    fail "$on_failure"
  echo "Checking the worker stays up..."
  sleep "$SETTLE_S"
  for container in $(compose ps --all --quiet worker); do
    state="$(docker inspect --format '{{.State.Status}} {{.RestartCount}}' "$container")"
    [ "$state" = "running 0" ] ||
      fail "the worker isn't staying up (see its logs). $on_failure"
  done
fi

# --- Record it ---

if [ -n "$old" ] && [ "$old" != "$tag" ]; then echo "$old" >"$STATE/previous"; fi
echo "$tag" >"$STATE/current"

# Old releases' files and images: the disk is small. The current and previous ones are
# always kept.
# shellcheck disable=SC2012 # names are commit ids
ls -1t "$GENIAL_HOME/releases" | tail -n +$((KEEP_RELEASES + 1)) | while read -r name; do
  if [ "$name" != "$(current_tag)" ] && [ "$name" != "$(previous_tag)" ]; then
    rm -rf "${GENIAL_HOME:?}/releases/${name:?}"
    docker image ls --format '{{.Repository}}:{{.Tag}}' |
      grep -E "(-agents|-api):${name}$" | xargs -r docker image rm >/dev/null 2>&1 || true
  fi
done

echo "Deployed $tag. Previous: $(previous_tag)"
