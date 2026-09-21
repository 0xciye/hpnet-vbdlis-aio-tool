#!/bin/sh
set -eu

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
daily="/backups/daily"
weekly="/backups/weekly"
monthly="/backups/monthly"
mkdir -p "$daily" "$weekly" "$monthly"
target="$daily/hpnet-$stamp.dump"
temporary="$target.partial"

pg_dump --format=custom --no-owner --no-privileges --file="$temporary"
pg_restore --list "$temporary" >/dev/null
mv "$temporary" "$target"

day_of_week="$(date -u +%u)"
day_of_month="$(date -u +%d)"
[ "$day_of_week" = "7" ] && cp "$target" "$weekly/$(basename "$target")"
[ "$day_of_month" = "01" ] && cp "$target" "$monthly/$(basename "$target")"

find "$daily" -type f -name '*.dump' -mtime +7 -delete
find "$weekly" -type f -name '*.dump' -mtime +28 -delete
find "$monthly" -type f -name '*.dump' -mtime +93 -delete
printf '%s backup_success file=%s\n' "$(date -u +%FT%TZ)" "$target"
