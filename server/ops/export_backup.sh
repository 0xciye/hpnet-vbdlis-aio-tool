#!/bin/sh
set -eu

project="${HPNET_PROJECT_DIR:-/opt/hpnet-license-platform}"
compose_file="$project/server/compose.yaml"
env_file="$project/.env"

valid_name() {
    case "$1" in
        hpnet-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]T[0-9][0-9][0-9][0-9][0-9][0-9]Z.dump) return 0 ;;
        *) return 1 ;;
    esac
}

case "${1:-}" in
    prepare)
        cd "$project"
        latest="$(docker compose --env-file "$env_file" -f "$compose_file" exec -T backup \
            sh -c 'ls -1t /backups/daily/*.dump 2>/dev/null | head -n 1')"
        name="$(basename "$latest")"
        valid_name "$name" || { printf '%s\n' 'invalid backup name' >&2; exit 1; }
        docker compose --env-file "$env_file" -f "$compose_file" exec -T backup \
            pg_restore --list "$latest" >/dev/null
        exported="/tmp/offsite-$name"
        rm -f -- "$exported"
        docker compose --env-file "$env_file" -f "$compose_file" cp \
            "backup:$latest" "$exported" >/dev/null
        chmod 0600 "$exported"
        sha256="$(sha256sum "$exported" | awk '{print $1}')"
        size="$(stat -c %s "$exported")"
        printf 'name=%s\npath=%s\nsha256=%s\nsize=%s\n' "$name" "$exported" "$sha256" "$size"
        ;;
    cleanup)
        name="${2:-}"
        valid_name "$name" || { printf '%s\n' 'invalid backup name' >&2; exit 1; }
        rm -f -- "/tmp/offsite-$name"
        ;;
    *)
        printf 'usage: %s prepare | cleanup BACKUP_NAME\n' "$0" >&2
        exit 2
        ;;
esac
