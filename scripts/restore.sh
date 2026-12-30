#!/bin/sh
# Goes back to a backup. The current database is kept under another name, so this can be undone.
#   scripts/restore.sh satrika-20261223-150000 [--yes]
set -eu
cd "$(dirname "$0")/.."
name="${1:?Give the backup name, such as satrika-20261223-150000}"
case "$name" in *[!A-Za-z0-9-]*) echo "Give the backup name without a path or an ending." >&2; exit 1 ;; esac
[ -f "backups/$name.dump" ] || { echo "backups/$name.dump does not exist." >&2; exit 1; }
if [ "${2:-}" != "--yes" ]; then
  printf 'Go back to %s? Work done since then will no longer be visible. Type yes to continue: ' "$name"
  read -r answer; [ "$answer" = yes ] || { echo "Nothing was changed."; exit 0; }
fi
export MSYS_NO_PATHCONV=1
docker compose stop api worker scheduler
ok=0; docker compose --profile backup run --rm -T backup-db restore "$name" || ok=1
if [ $ok = 0 ]; then
  [ ! -f "backups/$name.files.tar" ] || docker compose --profile backup run --rm -T backup-files python -m app.cli files-restore "/srv/backups/$name.files.tar"
  # Cached permissions and queued jobs belong to the database that was just replaced.
  docker compose exec -T redis sh -c 'REDISCLI_AUTH=$REDIS_PASSWORD redis-cli FLUSHDB' > /dev/null
fi
docker compose up -d api worker scheduler
[ $ok = 0 ] || { echo "The restore failed. The database was not changed." >&2; exit 1; }
echo "Satrika is running on the restored data. Everyone may need to sign in again."
