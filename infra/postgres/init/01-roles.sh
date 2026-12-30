#!/bin/sh
# Runs once, when the database volume is first created.
# satrika_owner    owns the schema and runs migrations. Never used by the running app.
# satrika_app      serves school requests. Row-level security applies to it.
# satrika_platform serves sign-in, the platform console and background jobs. Bypasses RLS.
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v owner_pw="$OWNER_DB_PASSWORD" -v app_pw="$APP_DB_PASSWORD" -v platform_pw="$PLATFORM_DB_PASSWORD" <<'SQL'
CREATE ROLE satrika_owner LOGIN PASSWORD :'owner_pw' NOSUPERUSER NOCREATEROLE;
CREATE ROLE satrika_app LOGIN PASSWORD :'app_pw' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE satrika_platform LOGIN PASSWORD :'platform_pw' NOSUPERUSER BYPASSRLS;
ALTER DATABASE satrika OWNER TO satrika_owner;
ALTER SCHEMA public OWNER TO satrika_owner;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO satrika_app, satrika_platform;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS btree_gist;
SQL
