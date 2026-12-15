#!/usr/bin/env bash
# Create the local Postgres role and database used by ACE Intelligence (idempotent).
# Usage: sudo -u postgres scripts/setup_db.sh   (or run as a superuser)
set -euo pipefail
psql -v ON_ERROR_STOP=1 <<'SQL'
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ace') THEN CREATE ROLE ace LOGIN PASSWORD 'ace'; END IF;
END $$;
SQL
psql -tc "SELECT 1 FROM pg_database WHERE datname = 'ace'" | grep -q 1 || createdb -O ace ace
echo "database ready: postgresql+psycopg://ace:ace@localhost:5432/ace"
