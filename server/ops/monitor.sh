#!/bin/sh
set -u

project_dir="${HPNET_MONITOR_PROJECT_DIR:-/opt/hpnet-license-platform}"
compose_file="$project_dir/server/compose.yaml"
env_file="$project_dir/.env"
domain="${HPNET_MONITOR_DOMAIN:-license.ciyetools.me}"
maximum_backup_age="${HPNET_MONITOR_MAX_BACKUP_AGE_SECONDS:-93600}"
maximum_disk_percent="${HPNET_MONITOR_MAX_DISK_PERCENT:-85}"
minimum_tls_seconds="${HPNET_MONITOR_MIN_TLS_SECONDS:-1209600}"
state_dir="${HPNET_MONITOR_STATE_DIR:-/var/lib/hpnet-monitor}"
webhook="${HPNET_MONITOR_WEBHOOK_URL:-}"
problems=""

add_problem() {
    problems="${problems}${problems:+;}$1"
}

compose() {
    docker compose --env-file "$env_file" -f "$compose_file" "$@"
}

if [ ! -r "$env_file" ] || [ ! -r "$compose_file" ]; then
    add_problem "CONFIG_UNAVAILABLE"
else
    for service in api db caddy backup; do
        container="$(compose ps -q "$service" 2>/dev/null || true)"
        if [ -z "$container" ]; then
            add_problem "CONTAINER_MISSING:$service"
            continue
        fi
        status="$(docker inspect --format '{{.State.Status}}' "$container" 2>/dev/null || true)"
        health="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$container" 2>/dev/null || true)"
        [ "$status" = "running" ] || add_problem "CONTAINER_NOT_RUNNING:$service:$status"
        [ "$health" != "unhealthy" ] || add_problem "CONTAINER_UNHEALTHY:$service"
    done

    recovery_output="$(compose exec -T api python -m server.manage recover-payments 2>&1)" ||
        add_problem "PAYMENT_RECOVERY_FAILED"
    [ -z "$recovery_output" ] || printf '%s\n' "$recovery_output" >&2

    backup_epoch="$(compose exec -T backup sh -c \
        'latest=$(ls -1t /backups/daily/*.dump 2>/dev/null | head -n 1); [ -n "$latest" ] && stat -c %Y "$latest"' \
        2>/dev/null || true)"
    case "$backup_epoch" in
        ''|*[!0-9]*) add_problem "BACKUP_MISSING" ;;
        *)
            backup_age="$(( $(date +%s) - backup_epoch ))"
            [ "$backup_age" -le "$maximum_backup_age" ] || add_problem "BACKUP_STALE:${backup_age}s"
            ;;
    esac
fi

health_body="$(curl --fail --silent --show-error --max-time 15 "https://$domain/health" 2>/dev/null || true)"
case "$health_body" in
    *'"status":"ok"'*) ;;
    *) add_problem "HTTPS_HEALTH_FAILED" ;;
esac

certificate="$(timeout 20 openssl s_client -servername "$domain" -connect "$domain:443" </dev/null 2>/dev/null || true)"
if ! printf '%s' "$certificate" | openssl x509 -checkend "$minimum_tls_seconds" -noout >/dev/null 2>&1; then
    add_problem "TLS_EXPIRING_OR_UNAVAILABLE"
fi

disk_percent="$(df -P / | awk 'NR == 2 {gsub(/%/, "", $5); print $5}')"
case "$disk_percent" in
    ''|*[!0-9]*) add_problem "DISK_USAGE_UNKNOWN" ;;
    *) [ "$disk_percent" -le "$maximum_disk_percent" ] || add_problem "DISK_USAGE_HIGH:${disk_percent}%" ;;
esac

mkdir -p "$state_dir"
state_file="$state_dir/state"
previous="$(cat "$state_file" 2>/dev/null || true)"
status="PASS"
[ -z "$problems" ] || status="FAIL"
temporary="$state_file.tmp.$$"
printf '%s\n' "$status" >"$temporary"
mv "$temporary" "$state_file"

timestamp="$(date -u +%FT%TZ)"
printf '{"event":"production_monitor","timestamp":"%s","status":"%s","problems":"%s","disk_percent":%s}\n' \
    "$timestamp" "$status" "$problems" "${disk_percent:-0}"

if [ -n "$webhook" ] && [ "$status" != "$previous" ]; then
    escaped="$(printf '%s' "$problems" | sed 's/\\/\\\\/g; s/"/\\"/g')"
    payload="{\"event\":\"HPNET_MONITOR_$status\",\"domain\":\"$domain\",\"problems\":\"$escaped\",\"timestamp\":\"$timestamp\"}"
    curl --fail --silent --show-error --max-time 15 \
        -H 'Content-Type: application/json' --data "$payload" "$webhook" >/dev/null || true
fi

[ "$status" = "PASS" ]
