#!/bin/sh
# Creates .env with random local secrets. Never overwrites an existing file.
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
if [ -f "$root/.env" ]; then echo ".env already exists. Nothing changed."; exit 0; fi
secret() { od -An -N"$1" -tx1 /dev/urandom | tr -d ' \n'; }
umask 077
while IFS= read -r line || [ -n "$line" ]; do
  case "$line" in
    POSTGRES_PASSWORD=|OWNER_DB_PASSWORD=|APP_DB_PASSWORD=|PLATFORM_DB_PASSWORD=|REDIS_PASSWORD=|S3_SECRET_KEY=)
      printf '%s%s\n' "$line" "$(secret 20)" ;;
    S3_ACCESS_KEY=) printf '%s%s\n' "$line" "$(secret 10)" ;;
    SECRET_KEY=) printf '%s%s\n' "$line" "$(secret 48)" ;;
    DEMO_PASSWORD=) printf '%sSatrika-%s\n' "$line" "$(secret 3)" ;;
    *) printf '%s\n' "$line" ;;
  esac
done < "$root/.env.example" > "$root/.env"
echo "Created .env with new local secrets. The demo password is DEMO_PASSWORD in that file."
