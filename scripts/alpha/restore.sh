#!/usr/bin/env bash
# Replaces the databases with a backup. EVERYTHING WRITTEN SINCE THAT BACKUP IS LOST.
# Read docs/runbooks/alpha-hosting.md first.
#
#   restore.sh latest           the newest complete backup
#   restore.sh <name>           one from `backup.sh list`
#
# --yes doesn't ask to confirm. --no-backup doesn't save the databases as they are first
# (only for a new server, or when they can't be dumped).
#
# On a deployment spread over several hosts, stop the services on the other hosts first.
set -euo pipefail

# shellcheck source=scripts/alpha/lib.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"

which=""
yes=""
backup=yes
for argument in "$@"; do
  case "$argument" in
    --yes) yes=yes ;;
    --no-backup) backup="" ;;
    -*) fail "unknown option: $argument" ;;
    *) [ -z "$which" ] || fail "name one backup"; which="$argument" ;;
  esac
done
[ -n "$which" ] || fail "usage: restore.sh [--yes] [--no-backup] latest|<name>"
printf '%s' "$which" | grep -qE '^(latest|[0-9]{8}T[0-9]{6}Z)$' ||
  fail "not a backup's name: $which"

check_settings_file
IMAGE_TAG="$(current_tag)"
[ -n "$IMAGE_TAG" ] || fail "deploy a release first: restore uses its images"
take_lock
load_services
check_ports

# "latest" means the one that is newest now, not the one made just below.
if [ "$which" = latest ]; then
  which="$(compose run --rm -T backup list | grep -E '^[0-9]{8}T[0-9]{6}Z$' | tail -n 1)" ||
    fail "there is no complete backup"
fi

if [ -z "$yes" ]; then
  echo "This replaces the databases with the backup $which."
  printf 'Type "restore" to go on: '
  read -r answer
  [ "$answer" = restore ] || fail "nothing was changed"
fi

users=""
for name in api worker admin temporal-ui temporal; do
  if has_service "$name"; then users="$users $name"; fi
done
echo "Stopping:$users..."
# shellcheck disable=SC2086
if [ -n "$users" ]; then compose stop $users; fi

if [ -n "$backup" ]; then
  echo "Saving the databases as they are..."
  compose run --rm -T backup create ||
    fail "the backup failed, so nothing was replaced. Start again with: deploy.sh --no-migrate $IMAGE_TAG"
fi

echo "Restoring $which..."
compose run --rm -T restore restore "$which" ||
  fail "the restore failed: the services are still stopped. Fix the cause and run it again"

# The backup may be older than this release's schema.
if has_service api; then
  if has_service postgres; then compose up -d --wait postgres; fi
  echo "Migrating..."
  compose run --rm -T migrate || fail "restored, but the migration failed: the services are still stopped"
fi
echo "Starting services..."
compose up -d --wait
if has_service worker; then
  compose run --rm -T tools python -m genai_social.agents.workflows.sync_schedules --apply
fi
echo "Restored $which."
