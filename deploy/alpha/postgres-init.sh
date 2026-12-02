#!/bin/bash
# Runs once, when Postgres creates its data folder: a role and a database for the app,
# and a role and two databases for Temporal. Neither role is a superuser, and neither can
# connect to the other's databases. A managed Postgres needs the same, done by hand.
set -euo pipefail

: "${DB_PASSWORD:?DB_PASSWORD is not set}"
: "${TEMPORAL_DB_PASSWORD:?TEMPORAL_DB_PASSWORD is not set}"

# Passwords reach psql through its environment, never its command line.
psql --no-psqlrc --set=ON_ERROR_STOP=1 --username=postgres --dbname=postgres <<'SQL'
\getenv app_password DB_PASSWORD
\getenv temporal_password TEMPORAL_DB_PASSWORD
CREATE ROLE genai_app LOGIN PASSWORD :'app_password';
CREATE ROLE temporal LOGIN PASSWORD :'temporal_password';
CREATE DATABASE genai OWNER genai_app;
CREATE DATABASE temporal OWNER temporal;
CREATE DATABASE temporal_visibility OWNER temporal;
REVOKE CONNECT, TEMPORARY ON DATABASE genai, temporal, temporal_visibility FROM PUBLIC;
\connect genai
-- Only a superuser can create it: the migrations then find it there.
CREATE EXTENSION vector;
SQL
