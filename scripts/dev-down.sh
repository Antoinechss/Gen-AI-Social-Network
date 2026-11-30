#!/usr/bin/env bash
# Stops everything scripts/dev-up.sh started, newest first, then Postgres. Keeps all
# data (the Postgres volume and ~/temporal-dev.db) and the logs. Safe to run again.
set -euo pipefail

# shellcheck source=scripts/dev-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/dev-lib.sh"

echo "Stopping services..."
stop_services

if docker info >/dev/null 2>&1; then
  compose stop postgres >/dev/null 2>&1 || {
    echo "dev-down: couldn't stop Postgres" >&2
    exit 1
  }
  echo "  stopped postgres"
else
  echo "  Docker isn't running, so neither is Postgres"
fi
echo "Everything is stopped."
