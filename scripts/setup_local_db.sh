#!/usr/bin/env bash
# Creates the local roles, the dev and test databases, and .env.
# Needs a running PostgreSQL where you are an admin. Uses PGHOST/PGPORT if set.
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ -e .env ]]; then
  echo ".env already exists, so nothing was changed. Remove it first to start again." >&2
  exit 1
fi
HOST="${PGHOST:-localhost}"; [[ "$HOST" == /* ]] && HOST=localhost
PORT_DB="${PGPORT:-5432}"
OWNER_PW="$(openssl rand -hex 16)"
APP_PW="$(openssl rand -hex 16)"

psql -v ON_ERROR_STOP=1 -q -d postgres <<SQL
SELECT 'CREATE ROLE clayox_owner' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'clayox_owner') \gexec
SELECT 'CREATE ROLE clayox_app' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'clayox_app') \gexec
ALTER ROLE clayox_owner LOGIN PASSWORD '$OWNER_PW';
ALTER ROLE clayox_app LOGIN PASSWORD '$APP_PW';
SELECT 'CREATE DATABASE clayox_dev OWNER clayox_owner' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'clayox_dev') \gexec
SELECT 'CREATE DATABASE clayox_test OWNER clayox_owner' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'clayox_test') \gexec
SQL

umask 077
sed -e "s|clayox_app:PASSWORD@localhost:5432|clayox_app:$APP_PW@$HOST:$PORT_DB|" \
    -e "s|clayox_owner:PASSWORD@localhost:5432|clayox_owner:$OWNER_PW@$HOST:$PORT_DB|" \
    -e "s|^ENCRYPTION_KEYS=.*|ENCRYPTION_KEYS=$(openssl rand -base64 32 | tr '+/' '-_')|" \
    -e "s|^SECRET_KEY= .*|SECRET_KEY=$(openssl rand -hex 32)|" .env.example > .env
echo "Done. Databases clayox_dev and clayox_test are ready, and .env was created."
