#!/usr/bin/env bash
# Creates the decision ledger's database, its tables and the gateway's
# append-only role in the stack's own Postgres. Runs as the one-shot
# `aoa-ledger-init` compose service with the server's admin credentials as PG*
# variables; the gateway never holds them. Idempotent.
#
# For a Postgres server of your own, run the same two steps as its owner:
# create the role and database, then ledger_schema.sql (see docs/PRODUCTION.md).
set -euo pipefail

DB="${AOA_LEDGER_DATABASE:-aoa_ledger}"
ROLE="${AOA_LEDGER_USER:-aoa_ledger}"
HERE="$(cd "$(dirname "$0")" && pwd)"

if [ -z "${AOA_LEDGER_PASSWORD:-}" ]; then
  echo "ledger-init: AOA_LEDGER_PASSWORD is not set; skipped (the file ledger needs no database)"
  exit 0
fi
if [ "${AOA_LEDGER_HOST:-postgres}" != "postgres" ]; then
  echo "ledger-init: the ledger is on ${AOA_LEDGER_HOST}, not this stack's Postgres; prepare it there (docs/PRODUCTION.md)"
  exit 0
fi

psql -d postgres -v ON_ERROR_STOP=1 -q -v role="${ROLE}" -v pw="${AOA_LEDGER_PASSWORD}" -v db="${DB}" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN', :'role') WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'role') \gexec
SELECT format('ALTER ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', :'role', :'pw') \gexec
SELECT format('CREATE DATABASE %I', :'db') WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'db') \gexec
SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', :'db') \gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO %I', :'db', :'role') \gexec
SQL
psql -d "${DB}" -v ON_ERROR_STOP=1 -q -v role="${ROLE}" -f "${HERE}/ledger_schema.sql"
echo "ledger-init: database ${DB} ready; ${ROLE} may read and append only"
