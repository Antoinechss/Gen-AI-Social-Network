#!/usr/bin/env bash
# Stops everything scripts/dev-up.sh started: the proxy first, Postgres last. Keeps all
# data (the Postgres and storage volumes, and ~/temporal-dev.db) and the logs. Safe to
# run again.
set -euo pipefail

# shellcheck source=scripts/dev-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/dev-lib.sh"

docker_runs=""
if docker info >/dev/null 2>&1; then docker_runs=yes; fi

echo "Stopping services..."
if [ -n "$docker_runs" ]; then
  if compose stop proxy >/dev/null 2>&1; then
    echo "  stopped proxy"
  else
    echo "dev-down: couldn't stop the proxy" >&2
  fi
fi
stop_services

if [ -n "$docker_runs" ]; then
  compose stop s3 postgres >/dev/null 2>&1 || {
    echo "dev-down: couldn't stop the storage and Postgres" >&2
    exit 1
  }
  echo "  stopped s3 and postgres"
else
  echo "  Docker isn't running, so neither are the proxy, the storage and Postgres"
fi
echo "Everything is stopped."
