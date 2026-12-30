#!/bin/sh
# Backup and restore, run by scripts/backup.* and scripts/restore.*.
#   dump <name>      writes /backups/<name>.dump and checks that it can be read
#   check <name>     restores the dump into a scratch database, compares it with the live one, and drops the scratch copy
#   restore <name>   restores into a new database, then swaps names. The current database is kept, renamed.
set -eu
action="$1"; name="$2"; file="/backups/$name.dump"
sql() { psql -v ON_ERROR_STOP=1 -qAt -d "$1" -c "$2"; }

# One line for each table with its exact number of rows, plus the fee ledger's balance.
census() {
  sql "$1" "SELECT format('SELECT %L || count(*) FROM %I.%I', relname || ' ', schemaname, relname) FROM pg_stat_user_tables ORDER BY relname" | psql -qAt -d "$1"
  sql "$1" "SELECT 'ledger ' || coalesce(sum(debit_paise - credit_paise), 0) FROM fee_ledger"
  sql "$1" "SELECT 'policies ' || count(*) FROM pg_policies"
}

load() {
  psql -v ON_ERROR_STOP=1 -q -d postgres -c "CREATE DATABASE $1 OWNER satrika_owner"
  pg_restore --exit-on-error -j 2 -d "$1" "$file"
}

case "$action" in
  dump)
    pg_dump -Fc -f "$file.partial" satrika
    pg_restore --list "$file.partial" > /dev/null
    mv "$file.partial" "$file"
    echo "Database saved to backups/$name.dump ($(du -h "$file" | cut -f1))."
    ;;
  check)
    psql -q -d postgres -c "DROP DATABASE IF EXISTS satrika_check"
    load satrika_check
    census satrika > /tmp/live; census satrika_check > /tmp/copy
    psql -q -d postgres -c "DROP DATABASE satrika_check"
    if diff /tmp/live /tmp/copy; then echo "The backup matches the live database: $(wc -l < /tmp/copy) checks."; else echo "The lines above differ (left: now, right: backup). That is normal if people have worked since the backup."; fi
    ;;
  restore)
    [ -f "$file" ] || { echo "backups/$name.dump doesn't exist." >&2; exit 1; }
    stamp=$(date +%Y%m%d%H%M%S)
    load "satrika_new_$stamp"
    psql -q -d postgres -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname IN ('satrika', 'satrika_new_$stamp') AND pid <> pg_backend_pid()" > /dev/null
    psql -v ON_ERROR_STOP=1 -q -d postgres -c "ALTER DATABASE satrika RENAME TO satrika_before_$stamp" -c "ALTER DATABASE satrika_new_$stamp RENAME TO satrika"
    echo "Restored backups/$name.dump. What was there before is kept as the database satrika_before_$stamp."
    ;;
  *) echo "Unknown action: $action" >&2; exit 2 ;;
esac
