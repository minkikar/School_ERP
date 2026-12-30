#!/bin/sh
# Saves the database and every uploaded file to the backups folder, then proves the database copy can be restored.
# Skip the test restore with: scripts/backup.sh --no-check
set -eu
cd "$(dirname "$0")/.."
name="satrika-$(date +%Y%m%d-%H%M%S)"
export MSYS_NO_PATHCONV=1
docker compose --profile backup run --rm -T backup-db dump "$name"
docker compose --profile backup run --rm -T backup-files python -m app.cli files-backup "/srv/backups/$name.files.tar"
[ "${1:-}" = "--no-check" ] || docker compose --profile backup run --rm -T backup-db check "$name"
echo "Backup $name is complete. Copy both files in the backups folder somewhere else as well."
