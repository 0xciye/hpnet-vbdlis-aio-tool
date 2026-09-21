#!/bin/sh
set -eu

if [ "$#" -ne 1 ] || [ ! -f "$1" ]; then
  echo "Usage: restore.sh /backups/daily/hpnet-TIMESTAMP.dump" >&2
  exit 2
fi
pg_restore --list "$1" >/dev/null
pg_restore --clean --if-exists --no-owner --no-privileges --exit-on-error --dbname="$PGDATABASE" "$1"
echo "restore_success file=$1"
