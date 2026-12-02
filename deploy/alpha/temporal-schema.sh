#!/bin/sh
# Creates Temporal's tables, or updates them after a Temporal upgrade. The databases
# exist already (postgres-init.sh, or made by hand on a managed Postgres).
set -eu

: "${SQL_PASSWORD:?TEMPORAL_DB_PASSWORD is not set}"
export SQL_PASSWORD
[ -n "${SQL_TLS_CA_FILE:-}" ] || unset SQL_TLS_CA_FILE
schemas=/etc/temporal/schema/postgresql/v12

tool() {
  temporal-sql-tool --plugin postgres12 --ep "$SQL_HOST" -p "$SQL_PORT" -u "$SQL_USER" \
    --db "$database" "$@"
}

# prepare <database> <schema folder>
prepare() {
  database=$1
  # Only on an empty database: on one that has tables, it fails and changes nothing,
  # where setup-schema without this check would reset the version.
  if tool update-schema -d "$schemas/$2/versioned" >/tmp/update.log 2>&1; then
    echo "$database: schema is up to date"
    return
  fi
  # Only for this error: an empty database has no version table (SQLSTATE 42P01).
  if ! grep -q 'relation \\"schema_version\\" does not exist' /tmp/update.log; then
    cat /tmp/update.log
    echo "$database: couldn't update its schema" >&2
    exit 1
  fi
  tool setup-schema -v 0.0
  tool update-schema -d "$schemas/$2/versioned"
  echo "$database: schema created"
}

prepare "$TEMPORAL_DB_NAME" temporal
prepare "$TEMPORAL_VISIBILITY_DB_NAME" visibility
