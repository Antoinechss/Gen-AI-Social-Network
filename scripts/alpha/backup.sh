#!/usr/bin/env bash
# Backs up the databases to the backup bucket, and deletes backups older than the
# retention (14 days). Run every night by the genial-backup timer (bootstrap.sh).
#
#   backup.sh         make a backup
#   backup.sh list    the backups in the bucket
set -euo pipefail

# shellcheck source=scripts/alpha/lib.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"

command="${1:-create}"
case "$command" in create | list) ;; *) fail "usage: backup.sh [list]" ;; esac

check_settings_file
IMAGE_TAG="$(current_tag)"
[ -n "$IMAGE_TAG" ] || fail "nothing is deployed yet"
# Listing changes nothing, so it can run beside a deploy.
if [ "$command" = create ]; then take_lock; fi

compose run --rm -T backup "$command"
