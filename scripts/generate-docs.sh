#!/bin/sh
# Rewrites docs/DATABASE_SCHEMA.md, docs/API_DOCUMENTATION.md and the web app's list of names from the running code.
set -eu
cd "$(dirname "$0")/.."
docker compose exec -T api python -m app.describe schema > docs/DATABASE_SCHEMA.md
docker compose exec -T api python -m app.describe api > docs/API_DOCUMENTATION.md
docker compose exec -T api python -m app.cli web-names > frontend/src/lib/names.ts
echo "Updated docs/DATABASE_SCHEMA.md, docs/API_DOCUMENTATION.md and frontend/src/lib/names.ts."
