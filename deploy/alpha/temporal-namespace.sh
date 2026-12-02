#!/bin/sh
# Creates the namespace once the server answers. Safe to run again.
set -eu

attempt=0
until temporal operator cluster health --address "$TEMPORAL_ADDRESS" >/dev/null 2>&1; do
  attempt=$((attempt + 1))
  [ "$attempt" -le 60 ] || { echo "Temporal didn't become healthy" >&2; exit 1; }
  sleep 2
done

describe() {
  temporal operator namespace describe -n "$NAMESPACE" --address "$TEMPORAL_ADDRESS" \
    >/dev/null 2>&1
}

attempt=0
until describe; do
  temporal operator namespace create -n "$NAMESPACE" --retention "$RETENTION" \
    --address "$TEMPORAL_ADDRESS" || true
  attempt=$((attempt + 1))
  [ "$attempt" -le 30 ] || { echo "couldn't create namespace $NAMESPACE" >&2; exit 1; }
  sleep 2
done
# The server's caches take a moment to see a new namespace.
echo "namespace $NAMESPACE is ready"
